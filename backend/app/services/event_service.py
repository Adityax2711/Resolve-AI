"""Real-time SSE event publishing (Redis Pub/Sub) and streaming helpers.

IMPORTANT: Redis Pub/Sub is a transient live update channel, NOT durable storage.
Event replay is not supported; clients must reconcile missed transitions using
the PostgreSQL-backed REST endpoints.
"""

import asyncio
import contextlib
import json
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.redis import create_redis_client
from app.models.agent_run import AgentRun
from app.models.refund_case import RefundCase
from app.observability.metrics import REDIS_ERRORS_TOTAL

logger = logging.getLogger(__name__)

_SENSITIVE_EVENT_KEYS = frozenset(
    {
        "email",
        "customer_email",
        "full_name",
        "password",
        "password_hash",
        "token",
        "access_token",
        "refresh_token",
        "authorization_token",
        "authorization_ref",
        "api_key",
        "secret",
    }
)


def case_events_channel(case_id: str | uuid.UUID) -> str:
    """Return Redis Pub/Sub channel name for a refund case."""
    return f"resolveai:case:{case_id}:events"


def _sanitize_event_data(data: dict[str, Any]) -> dict[str, Any]:
    """Strip sensitive PII/token keys before publishing to Pub/Sub or SSE."""
    return {k: v for k, v in data.items() if k.lower() not in _SENSITIVE_EVENT_KEYS}


def _format_sse_frame(*, event_id: str, event: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, default=str, separators=(",", ":"))
    return f"id: {event_id}\nevent: {event}\ndata: {payload}\n\n"


async def publish_case_event(
    *,
    case_id: str | uuid.UUID,
    event_type: str,
    data: dict[str, Any],
    redis_client: Redis | None = None,
) -> bool:
    """Publish a workflow transition event to Redis Pub/Sub without failing the workflow."""
    event_id = str(uuid.uuid4())
    envelope = {
        "event_id": event_id,
        "timestamp": datetime.now(UTC).isoformat(),
        "case_id": str(case_id),
        **_sanitize_event_data(data),
    }
    payload = json.dumps({"event": event_type, **envelope}, default=str)
    channel = case_events_channel(case_id)

    owns_client = redis_client is None
    client = redis_client or create_redis_client()
    try:
        await client.publish(channel, payload)
        return True
    except Exception as exc:
        REDIS_ERRORS_TOTAL.labels(operation="publish").inc()
        logger.warning(
            "Redis Pub/Sub publish skipped for case %s event %s: %s",
            case_id,
            event_type,
            exc.__class__.__name__,
        )
        return False
    finally:
        if owns_client:
            with contextlib.suppress(Exception):
                await client.aclose()


async def stream_case_events(
    *,
    case_id: uuid.UUID,
    session_factory: async_sessionmaker[AsyncSession],
    redis_client: Redis,
    heartbeat_seconds: float = 15.0,
    max_events: int | None = None,
) -> AsyncIterator[str]:
    """Yield SSE frames: initial DB snapshot, live Redis Pub/Sub events, and heartbeats."""
    emitted = 0

    def _can_emit_more() -> bool:
        return max_events is None or emitted < max_events

    async with session_factory() as session:
        case = await session.scalar(select(RefundCase).where(RefundCase.id == case_id))
        latest_run = await session.scalar(
            select(AgentRun)
            .where(AgentRun.case_id == case_id)
            .order_by(AgentRun.started_at.desc())
            .limit(1)
        )
    if case is not None and _can_emit_more():
        emitted += 1
        yield _format_sse_frame(
            event_id=str(uuid.uuid4()),
            event="snapshot",
            data={
                "case_id": str(case.id),
                "case_status": case.status,
                "workflow_status": latest_run.status if latest_run else "pending",
                "step_count": latest_run.step_count if latest_run else 0,
                "replay_supported": False,
                "timestamp": datetime.now(UTC).isoformat(),
            },
        )

    if not _can_emit_more():
        return

    channel = case_events_channel(case_id)
    pubsub = redis_client.pubsub()
    try:
        await pubsub.subscribe(channel)
    except Exception as exc:
        REDIS_ERRORS_TOTAL.labels(operation="publish").inc()
        logger.warning("SSE Redis subscribe unavailable for case %s: %s", case_id, exc)
        yield _format_sse_frame(
            event_id=str(uuid.uuid4()),
            event="stream_degraded",
            data={
                "case_id": str(case_id),
                "message": "Live Redis event stream unavailable; poll REST status endpoints.",
                "timestamp": datetime.now(UTC).isoformat(),
            },
        )
        return

    last_heartbeat = asyncio.get_running_loop().time()
    try:
        while _can_emit_more():
            try:
                message = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=min(1.0, heartbeat_seconds),
                )
            except Exception as exc:
                logger.warning("SSE Redis read failed for case %s: %s", case_id, exc)
                yield _format_sse_frame(
                    event_id=str(uuid.uuid4()),
                    event="stream_degraded",
                    data={
                        "case_id": str(case_id),
                        "message": "Live event stream interrupted; reconnect and sync via REST.",
                        "timestamp": datetime.now(UTC).isoformat(),
                    },
                )
                break

            now_loop = asyncio.get_running_loop().time()
            if message is not None and message.get("type") == "message":
                raw_data = message.get("data", "{}")
                try:
                    parsed = json.loads(raw_data)
                except (TypeError, json.JSONDecodeError):
                    parsed = {}
                event_name = str(parsed.pop("event", "workflow_update"))
                event_id = str(parsed.get("event_id") or uuid.uuid4())
                emitted += 1
                yield _format_sse_frame(
                    event_id=event_id,
                    event=event_name,
                    data=_sanitize_event_data(parsed),
                )
                last_heartbeat = now_loop
                continue

            if now_loop - last_heartbeat >= heartbeat_seconds:
                emitted += 1
                yield _format_sse_frame(
                    event_id=str(uuid.uuid4()),
                    event="heartbeat",
                    data={
                        "case_id": str(case_id),
                        "timestamp": datetime.now(UTC).isoformat(),
                    },
                )
                last_heartbeat = now_loop
                await asyncio.sleep(0)
    except asyncio.CancelledError:
        raise
    finally:
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
