"""Unit tests for deterministic risk scoring and fraud indicators."""

from datetime import UTC, datetime, timedelta

from app.services.risk_service import (
    RiskEvaluationInput,
    compute_days_since_delivery,
    evaluate_risk,
)


def _base_input(**overrides: object) -> RiskEvaluationInput:
    defaults: dict[str, object] = {
        "order_found": True,
        "order_status": "delivered",
        "order_total_cents": 10000,
        "order_refunded_cents": 0,
        "requested_amount_cents": 5000,
        "order_currency": "USD",
        "requested_currency": "USD",
        "customer_found": True,
        "customer_tier": "standard",
        "account_age_days": 365,
        "prior_refund_cases_count": 0,
        "prior_approved_refunds_count": 0,
        "days_since_delivery": 5,
        "category": "damaged",
    }
    defaults.update(overrides)
    return RiskEvaluationInput(**defaults)  # type: ignore[arg-type]


def test_low_risk_standard_case() -> None:
    res = evaluate_risk(_base_input())
    assert res.risk_score == 0
    assert res.risk_tier == "low"
    assert res.fraud_score == 0.0
    assert res.factors == []


def test_missing_order_and_customer_explicitly_handled() -> None:
    res = evaluate_risk(_base_input(order_found=False, customer_found=False))
    assert res.risk_score == 60
    assert res.risk_tier == "high"
    assert "order_record" in res.missing_signals
    assert "customer_record" in res.missing_signals


def test_mutually_exclusive_amount_bands_and_no_double_counting() -> None:
    elevated = evaluate_risk(_base_input(requested_amount_cents=20000))
    assert elevated.risk_score == 12
    assert [f.code for f in elevated.factors] == ["AMOUNT_BAND_ELEVATED"]

    very_high = evaluate_risk(_base_input(requested_amount_cents=60000))
    assert very_high.risk_score == 25
    assert [f.code for f in very_high.factors] == ["AMOUNT_BAND_VERY_HIGH"]


def test_score_capped_at_100() -> None:
    res = evaluate_risk(
        _base_input(
            customer_tier="flagged",
            prior_approved_refunds_count=5,
            requested_amount_cents=60000,
            order_currency="EUR",
            requested_currency="USD",
            order_refunded_cents=1000,
            order_status="in_transit",
            category="damaged",
        )
    )
    assert res.risk_score == 100
    assert res.risk_tier == "critical"
    assert res.fraud_score == 1.0


def test_compute_days_since_delivery() -> None:
    now = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
    delivered = now - timedelta(days=10)
    assert compute_days_since_delivery(delivered, now=now) == 10
    assert compute_days_since_delivery(None, now=now) is None
