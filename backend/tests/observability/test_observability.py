"""Unit and integration tests for Langfuse redaction, failure isolation, OTel, and Prometheus."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.llm.mock import MockLLMProvider
from app.models.customer import Customer
from app.models.order import Order
from app.observability.langfuse import LangfuseTracker
from app.observability.metrics import (
    HTTP_REQUESTS_TOTAL,
    INVESTIGATION_RUNS_TOTAL,
    LLM_REQUESTS_TOTAL,
    REFUND_CASES_TOTAL,
    SIMULATED_REFUNDS_TOTAL,
)
from app.observability.redaction import redact_payload, redact_text
from app.observability.tracing import trace_span
from app.seeds.seed_data import DEV_DEFAULT_PASSWORD


class _SpyObservation:
    def __init__(self) -> None:
        self.updates: list[dict[str, Any]] = []

    def update(self, **kwargs: Any) -> None:
        self.updates.append(kwargs)


class _SpyContext:
    def __init__(self, obs: _SpyObservation) -> None:
        self._obs = obs

    def __enter__(self) -> _SpyObservation:
        return self._obs

    def __exit__(self, *args: object) -> None:
        return None


class _SpyLangfuseClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.observations: list[_SpyObservation] = []

    def start_as_current_observation(self, **kwargs: Any) -> _SpyContext:
        self.calls.append(kwargs)
        obs = _SpyObservation()
        self.observations.append(obs)
        return _SpyContext(obs)

    def flush(self) -> None:
        return None


class _BrokenLangfuseClient:
    def start_as_current_observation(self, **kwargs: Any) -> Any:
        raise RuntimeError("Langfuse network outage")

    def flush(self) -> None:
        raise RuntimeError("Langfuse flush failed")


def test_redaction_strips_pii_and_secrets() -> None:
    raw = {
        "customer_email": "alice@example.com",
        "reason_text": "Contact me at bob.smith@corp.io with sk-secret1234567890",
        "password": "my-secret-password",
        "nested": [{"authorization_token": "hr-12345", "amount_cents": 4500}],
    }
    redacted = redact_payload(raw)
    assert redacted["customer_email"] == "[REDACTED]"
    assert redacted["password"] == "[REDACTED]"
    assert "bob.smith@corp.io" not in redacted["reason_text"]
    assert "sk-secret1234567890" not in redacted["reason_text"]
    assert "[EMAIL_REDACTED]" in redacted["reason_text"]
    assert "[SECRET_REDACTED]" in redacted["reason_text"]
    assert redacted["nested"][0]["authorization_token"] == "[REDACTED]"
    assert redacted["nested"][0]["amount_cents"] == 4500
    assert redact_text("Bearer eyJhbGciOiJIUzI1NiJ9.xyz") == "[SECRET_REDACTED]"


def test_langfuse_disabled_mode_and_failure_isolation() -> None:
    tracker_off = LangfuseTracker(Settings(langfuse_enabled=False))
    assert tracker_off.is_enabled is False
    with tracker_off.observe_generation(
        name="test",
        provider="mock",
        model="mock",
        input_payload={"email": "x@y.com"},
    ) as obs:
        assert obs is None
    tracker_off.flush()

    # Broken client must never raise into business workflow
    tracker_broken = LangfuseTracker(Settings(langfuse_enabled=False))
    tracker_broken._client = _BrokenLangfuseClient()
    assert tracker_broken.is_enabled is True
    with tracker_broken.observe_investigation(
        case_id="c1", run_id="r1", thread_id="t1"
    ) as inv_obs:
        assert inv_obs is None
    tracker_broken.flush()


def test_langfuse_spy_receives_only_redacted_data() -> None:
    tracker = LangfuseTracker(Settings(langfuse_enabled=False))
    spy = _SpyLangfuseClient()
    tracker._client = spy

    with tracker.observe_generation(
        name="llm_classify",
        provider="mock",
        model="mock",
        input_payload={
            "customer_email": "pii@example.com",
            "reason_text": "Damaged item; email me at pii@example.com",
        },
        metadata={"api_key": "sk-supersecret123456"},
    ) as gen:
        tracker.record_generation_result(
            gen,
            output={"summary": "ok", "email": "pii@example.com"},
        )

    assert len(spy.calls) == 1
    sent_input = spy.calls[0]["input"]
    sent_meta = spy.calls[0]["metadata"]
    assert sent_input["customer_email"] == "[REDACTED]"
    assert "pii@example.com" not in sent_input["reason_text"]
    assert sent_meta["api_key"] == "[REDACTED]"
    assert spy.observations[0].updates[0]["output"]["email"] == "[REDACTED]"


def test_prometheus_metrics_avoid_high_cardinality_labels() -> None:
    forbidden_labels = {"case_id", "customer_id", "user_id", "email", "token", "order_id"}
    for metric in (
        HTTP_REQUESTS_TOTAL,
        INVESTIGATION_RUNS_TOTAL,
        LLM_REQUESTS_TOTAL,
        REFUND_CASES_TOTAL,
        SIMULATED_REFUNDS_TOTAL,
    ):
        assert forbidden_labels.isdisjoint(set(metric._labelnames))


async def test_metrics_endpoint_updates_after_real_operations_and_tracing_safe(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@resolveai.dev", "password": DEV_DEFAULT_PASSWORD},
    )
    assert login_resp.status_code == 200
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    uid = uuid.uuid4().hex[:8].upper()
    cust = Customer(
        external_id=f"CUST-OBS-{uid}",
        email=f"obs-{uid.lower()}@example.com",
        full_name="Obs User",
        tier="standard",
        account_age_days=200,
        lifetime_orders_count=4,
        lifetime_spend_cents=25000,
    )
    db_session.add(cust)
    await db_session.flush()
    now = datetime.now(UTC)
    order = Order(
        order_number=f"ORD-OBS-{uid}",
        customer_id=cust.id,
        status="delivered",
        total_amount_cents=5000,
        refunded_amount_cents=0,
        currency="USD",
        items=[{"sku": "OBS-1", "name": "Obs Item", "qty": 1, "unit_price_cents": 5000}],
        ordered_at=now - timedelta(days=5),
        delivered_at=now - timedelta(days=2),
    )
    db_session.add(order)
    await db_session.commit()

    with trace_span("test.investigation.call", {"test_id": uid}):
        inv = await client.post(
            "/api/v1/refunds/investigate",
            headers=headers,
            json={
                "customer_email": cust.email,
                "order_ref": order.order_number,
                "reason_text": "Damaged product arrived broken.",
                "requested_amount_cents": 5000,
                "currency": "USD",
            },
        )
    assert inv.status_code == 201
    assert "x-request-id" in inv.headers

    # Also invoke observed mock provider directly
    provider = MockLLMProvider()
    await provider.run_classify_observed(reason_text="Damaged item")

    metrics_resp = await client.get("/metrics")
    assert metrics_resp.status_code == 200
    body = metrics_resp.text
    assert "http_requests_total" in body
    assert "http_request_duration_seconds" in body
    assert "llm_requests_total" in body
    assert "investigation_runs_total" in body
    assert "simulated_refunds_total" in body
    assert "refund_cases_total" in body
