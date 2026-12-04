"""Unit tests for deterministic authorization rules and boundary conditions."""

from app.services.authorization_service import AuthorizationInput, evaluate_refund_authorization


def _base_auth(**overrides: object) -> AuthorizationInput:
    defaults: dict[str, object] = {
        "order_found": True,
        "order_status": "delivered",
        "order_total_amount_cents": 15000,
        "order_refunded_amount_cents": 0,
        "order_currency": "USD",
        "requested_amount_cents": 15000,
        "requested_currency": "USD",
        "customer_found": True,
        "customer_tier": "standard",
        "category": "damaged",
        "policy_within_window": True,
        "policy_auto_eligible": True,
        "risk_score": 10,
        "risk_tier": "low",
        "autonomous_refund_cap_cents": 15000,
        "max_auto_risk_score": 35,
    }
    defaults.update(overrides)
    return AuthorizationInput(**defaults)  # type: ignore[arg-type]


def test_exact_auto_cap_boundary_15000_cents_approves() -> None:
    res = evaluate_refund_authorization(_base_auth(requested_amount_cents=15000))
    assert res.decision == "AUTO_APPROVE"
    assert res.authorized_for_auto_refund is True
    assert res.approved_amount_cents == 15000
    assert res.currency == "USD"


def test_over_auto_cap_boundary_15001_cents_escalates() -> None:
    res = evaluate_refund_authorization(
        _base_auth(order_total_amount_cents=20000, requested_amount_cents=15001)
    )
    assert res.decision == "ESCALATE_HUMAN"
    assert res.authorized_for_auto_refund is False
    assert res.requires_human_review is True
    assert res.approved_amount_cents == 0


def test_non_usd_currency_supported_without_hardcoding() -> None:
    res = evaluate_refund_authorization(
        _base_auth(order_currency="EUR", requested_currency="EUR", requested_amount_cents=8000)
    )
    assert res.decision == "AUTO_APPROVE"
    assert res.currency == "EUR"
    assert res.approved_amount_cents == 8000


def test_currency_mismatch_escalates_safely() -> None:
    res = evaluate_refund_authorization(
        _base_auth(order_currency="EUR", requested_currency="USD", requested_amount_cents=8000)
    )
    assert res.decision == "ESCALATE_HUMAN"
    assert res.authorized_for_auto_refund is False


def test_already_refunded_order_rejected() -> None:
    res = evaluate_refund_authorization(
        _base_auth(order_status="refunded", order_refunded_amount_cents=15000)
    )
    assert res.decision == "REJECT"
    assert res.authorized_for_auto_refund is False


def test_outside_policy_window_rejected() -> None:
    res = evaluate_refund_authorization(_base_auth(policy_within_window=False))
    assert res.decision == "REJECT"
    assert res.authorized_for_auto_refund is False


def test_missing_order_fails_safely_to_human_review() -> None:
    res = evaluate_refund_authorization(
        _base_auth(order_found=False, order_total_amount_cents=None)
    )
    assert res.decision == "ESCALATE_HUMAN"
    assert res.authorized_for_auto_refund is False
    assert res.requires_human_review is True


def test_flagged_customer_always_escalated() -> None:
    res = evaluate_refund_authorization(_base_auth(customer_tier="flagged", risk_score=10))
    assert res.decision == "ESCALATE_HUMAN"
    assert res.authorized_for_auto_refund is False
