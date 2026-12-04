"""Integration tests for real-time SSE event streaming and Redis resilience."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.redis import create_redis_client
from app.models.customer import Customer
from app.models.order import Order
from app.models.refund_case import RefundCase
from app.seeds.seed_data import DEV_DEFAULT_PASSWORD
from app.services.event_service import publish_case_event, stream_case_events


async def _login(client: AsyncClient, email: str) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": DEV_DEFAULT_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def test_sse_endpoint_auth_and_snapshot_streaming(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    uid = uuid.uuid4().hex[:8].upper()
    cust = Customer(
        external_id=f"CUST-SSE-{uid}",
        email=f"sse-{uid.lower()}@example.com",
        full_name="SSE User",
        tier="standard",
        account_age_days=100,
        lifetime_orders_count=2,
        lifetime_spend_cents=10000,
    )
    db_session.add(cust)
    await db_session.flush()
    now = datetime.now(UTC)
    order = Order(
        order_number=f"ORD-SSE-{uid}",
        customer_id=cust.id,
        status="delivered",
        total_amount_cents=3500,
        refunded_amount_cents=0,
        currency="USD",
        items=[{"sku": "SSE-1", "name": "SSE Item", "qty": 1, "unit_price_cents": 3500}],
        ordered_at=now - timedelta(days=5),
        delivered_at=now - timedelta(days=2),
    )
    db_session.add(order)
    await db_session.commit()

    analyst_headers = await _login(client, "analyst@resolveai.dev")
    inv = await client.post(
        "/api/v1/refunds/investigate",
        headers=analyst_headers,
        json={
            "customer_email": cust.email,
            "order_ref": order.order_number,
            "reason_text": "Damaged mug on arrival.",
            "requested_amount_cents": 3500,
        },
    )
    assert inv.status_code == 201
    case_id = inv.json()["case_id"]

    # Invalid bearer token rejected
    unauth = await client.get(
        f"/api/v1/refunds/{case_id}/events",
        params={"max_events": 1},
        headers={"Authorization": "Bearer invalid-token"},
    )
    assert unauth.status_code == 401

    # Authorized client receives initial snapshot frame
    sse_resp = await client.get(
        f"/api/v1/refunds/{case_id}/events",
        params={"max_events": 1},
        headers=analyst_headers,
    )
    assert sse_resp.status_code == 200
    assert sse_resp.headers["content-type"].startswith("text/event-stream")
    assert "event: snapshot" in sse_resp.text
    assert '"replay_supported":false' in sse_resp.text


async def test_sse_live_pubsub_and_heartbeat_and_redis_failure_resilience(
    db_session: AsyncSession,
    migrated_test_engine: AsyncEngine,
) -> None:
    case = RefundCase(
        case_number=f"CASE-SSE-{uuid.uuid4().hex[:6].upper()}",
        customer_email="sse-live@example.com",
        reason_text="Broken item",
        currency="USD",
        status="INVESTIGATING",
        priority="medium",
        langgraph_thread_id=f"thread-sse-{uuid.uuid4()}",
    )
    db_session.add(case)
    await db_session.commit()

    factory = async_sessionmaker(
        migrated_test_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    redis_client = create_redis_client()
    collected: list[str] = []

    async def _consume() -> None:
        async for chunk in stream_case_events(
            case_id=case.id,
            session_factory=factory,
            redis_client=redis_client,
            heartbeat_seconds=0.25,
            max_events=3,
        ):
            collected.append(chunk)

    consumer = asyncio.create_task(_consume())
    await asyncio.sleep(0.15)
    published = await publish_case_event(
        case_id=case.id,
        event_type="classification_completed",
        data={"classification": "damaged", "email": "should-be-stripped@example.com"},
        redis_client=redis_client,
    )
    assert published is True
    await consumer
    await redis_client.aclose()

    joined = "".join(collected)
    assert "event: snapshot" in joined
    assert "event: classification_completed" in joined
    assert "event: heartbeat" in joined
    assert "should-be-stripped@example.com" not in joined

    # Simulate broken Redis -> graceful degradation, no exception raised
    broken_redis = Redis.from_url("redis://127.0.0.1:59999/0", socket_connect_timeout=0.2)
    ok = await publish_case_event(
        case_id=case.id,
        event_type="risk_assessed",
        data={"risk_level": "low"},
        redis_client=broken_redis,
    )
    assert ok is False
    degraded_chunks = [
        c
        async for c in stream_case_events(
            case_id=case.id,
            session_factory=factory,
            redis_client=broken_redis,
            heartbeat_seconds=0.2,
            max_events=3,
        )
    ]
    await broken_redis.aclose()
    assert any("event: stream_degraded" in c for c in degraded_chunks)
