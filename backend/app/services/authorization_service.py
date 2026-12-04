"""Deterministic Python refund authorization engine (Decision Gate).

All financial authorization decisions are made exclusively by deterministic
Python rules using integer minor units and explicit currency codes.
LLM recommendations are advisory only and NEVER authorize funds.
"""

from typing import Literal

from pydantic import BaseModel, Field

GateDecisionType = Literal["AUTO_APPROVE", "ESCALATE_HUMAN", "REJECT"]


class AuthorizationInput(BaseModel):
    """Inputs required by the deterministic decision gate."""

    order_found: bool
    order_status: str | None = None
    order_total_amount_cents: int | None = Field(default=None, ge=0)
    order_refunded_amount_cents: int = Field(default=0, ge=0)
    order_currency: str | None = None

    requested_amount_cents: int | None = Field(default=None, gt=0)
    requested_currency: str | None = None

    customer_found: bool = False
    customer_tier: str | None = None

    category: str
    policy_within_window: bool | None = None
    policy_auto_eligible: bool | None = None

    risk_score: int = Field(ge=0, le=100)
    risk_tier: str

    autonomous_refund_cap_cents: int = Field(default=15000, gt=0)
    max_auto_risk_score: int = Field(default=35, ge=0, le=100)


class AuthorizationDecision(BaseModel):
    """Deterministic authorization gate outcome."""

    decision: GateDecisionType
    authorized_for_auto_refund: bool
    requires_human_review: bool
    approved_amount_cents: int = Field(default=0, ge=0)
    currency: str
    reasons: list[str] = Field(default_factory=list)
    rule_checks: dict[str, bool] = Field(default_factory=dict)


def evaluate_refund_authorization(inp: AuthorizationInput) -> AuthorizationDecision:
    """Evaluate deterministic authorization rules.

    Missing or invalid conditions always fail safely (ESCALATE_HUMAN or REJECT),
    never auto-approving.
    """
    reasons: list[str] = []
    currency = (inp.order_currency or inp.requested_currency or "USD").upper()

    checks: dict[str, bool] = {
        "order_exists": inp.order_found,
        "customer_exists": inp.customer_found,
        "order_status_eligible": False,
        "currency_matches": False,
        "remaining_balance_sufficient": False,
        "policy_window_valid": inp.policy_within_window is True,
        "policy_category_auto_eligible": inp.policy_auto_eligible is True,
        "risk_within_threshold": inp.risk_score <= inp.max_auto_risk_score,
        "amount_within_auto_cap": False,
    }

    # 1. Missing order or customer -> fail safely to human review
    if not inp.order_found or inp.order_total_amount_cents is None:
        reasons.append("Order record missing or unverified.")
        return AuthorizationDecision(
            decision="ESCALATE_HUMAN",
            authorized_for_auto_refund=False,
            requires_human_review=True,
            approved_amount_cents=0,
            currency=currency,
            reasons=reasons,
            rule_checks=checks,
        )

    if not inp.customer_found:
        reasons.append("Customer record missing or unverified.")
        return AuthorizationDecision(
            decision="ESCALATE_HUMAN",
            authorized_for_auto_refund=False,
            requires_human_review=True,
            approved_amount_cents=0,
            currency=currency,
            reasons=reasons,
            rule_checks=checks,
        )

    # 2. Order status & remaining balance checks
    remaining_cents = inp.order_total_amount_cents - inp.order_refunded_amount_cents
    if inp.order_status in ("refunded", "cancelled") or remaining_cents <= 0:
        reasons.append(
            f"Order is not refundable (status={inp.order_status}, "
            f"remaining_cents={remaining_cents})."
        )
        return AuthorizationDecision(
            decision="REJECT",
            authorized_for_auto_refund=False,
            requires_human_review=False,
            approved_amount_cents=0,
            currency=currency,
            reasons=reasons,
            rule_checks=checks,
        )

    checks["order_status_eligible"] = inp.order_status in ("delivered", "partially_refunded")
    if not checks["order_status_eligible"]:
        reasons.append(f"Order status '{inp.order_status}' requires human review.")

    # 3. Currency validation (no hardcoded USD assumption)
    if inp.order_currency and inp.requested_currency:
        checks["currency_matches"] = (
            inp.order_currency.upper() == inp.requested_currency.upper()
        )
    else:
        checks["currency_matches"] = inp.order_currency is not None

    if not checks["currency_matches"]:
        reasons.append(
            f"Currency mismatch: order={inp.order_currency}, requested={inp.requested_currency}."
        )

    # 4. Requested amount & remaining balance validation (integer minor units)
    effective_amount = inp.requested_amount_cents or remaining_cents
    if effective_amount <= 0 or effective_amount > remaining_cents:
        reasons.append(
            f"Requested amount ({effective_amount} {currency}) exceeds remaining "
            f"refundable balance ({remaining_cents} {currency})."
        )
        return AuthorizationDecision(
            decision="REJECT",
            authorized_for_auto_refund=False,
            requires_human_review=False,
            approved_amount_cents=0,
            currency=currency,
            reasons=reasons,
            rule_checks=checks,
        )

    checks["remaining_balance_sufficient"] = True
    checks["amount_within_auto_cap"] = effective_amount <= inp.autonomous_refund_cap_cents

    # 5. Policy window check
    if inp.policy_within_window is False:
        reasons.append("Refund request is outside the applicable policy window.")
        return AuthorizationDecision(
            decision="REJECT",
            authorized_for_auto_refund=False,
            requires_human_review=False,
            approved_amount_cents=0,
            currency=currency,
            reasons=reasons,
            rule_checks=checks,
        )
    if inp.policy_within_window is None:
        reasons.append("Policy window could not be verified; escalating for human review.")

    # 6. Escalation triggers (high risk, flagged customer, cap exceeded, non-auto category)
    if inp.customer_tier == "flagged":
        reasons.append("Customer account is flagged.")
    if not checks["risk_within_threshold"]:
        reasons.append(
            f"Risk score {inp.risk_score} exceeds auto-approval threshold "
            f"{inp.max_auto_risk_score}."
        )
    if not checks["amount_within_auto_cap"]:
        reasons.append(
            f"Requested amount {effective_amount} {currency} exceeds autonomous cap "
            f"{inp.autonomous_refund_cap_cents} {currency}."
        )
    if not checks["policy_category_auto_eligible"]:
        reasons.append(
            f"Category '{inp.category}' is not eligible for autonomous approval."
        )

    if all(checks.values()) and inp.customer_tier != "flagged":
        return AuthorizationDecision(
            decision="AUTO_APPROVE",
            authorized_for_auto_refund=True,
            requires_human_review=False,
            approved_amount_cents=effective_amount,
            currency=currency,
            reasons=["All deterministic authorization checks passed."],
            rule_checks=checks,
        )

    return AuthorizationDecision(
        decision="ESCALATE_HUMAN",
        authorized_for_auto_refund=False,
        requires_human_review=True,
        approved_amount_cents=0,
        currency=currency,
        reasons=reasons or ["Deterministic gate requires human review."],
        rule_checks=checks,
    )


class HumanReviewAuthorizationInput(BaseModel):
    """Inputs for deterministic revalidation during human reviewer approval."""

    order_found: bool
    order_status: str | None = None
    order_total_amount_cents: int | None = Field(default=None, ge=0)
    order_refunded_amount_cents: int = Field(default=0, ge=0)
    order_currency: str | None = None

    approved_amount_cents: int = Field(gt=0)
    requested_currency: str | None = None
    policy_within_window: bool | None = None

    risk_tier: str = "medium"
    review_status: str = "pending"
    reviewer_role: str
    reviewer_refund_cap_cents: int = Field(default=50000, gt=0)


class HumanReviewAuthorizationResult(BaseModel):
    """Deterministic revalidation result for human review approval."""

    authorized: bool
    requires_senior_escalation: bool = False
    approved_amount_cents: int = 0
    currency: str
    reasons: list[str] = Field(default_factory=list)
    rule_checks: dict[str, bool] = Field(default_factory=dict)


def evaluate_human_review_authorization(
    inp: HumanReviewAuthorizationInput,
) -> HumanReviewAuthorizationResult:
    """Independently revalidate deterministic refund rules before human approval executes."""
    currency = (inp.order_currency or inp.requested_currency or "USD").upper()
    reasons: list[str] = []
    checks: dict[str, bool] = {
        "order_exists": inp.order_found,
        "order_status_eligible": False,
        "currency_matches": False,
        "remaining_balance_sufficient": False,
        "policy_window_not_expired": inp.policy_within_window is not False,
        "reviewer_role_permitted": False,
    }

    if not inp.order_found or inp.order_total_amount_cents is None:
        reasons.append("Order record missing; refund cannot be authorized.")
        return HumanReviewAuthorizationResult(
            authorized=False,
            currency=currency,
            reasons=reasons,
            rule_checks=checks,
        )

    remaining_cents = inp.order_total_amount_cents - inp.order_refunded_amount_cents
    checks["order_status_eligible"] = inp.order_status in ("delivered", "partially_refunded")
    if not checks["order_status_eligible"]:
        reasons.append(f"Order status '{inp.order_status}' is not eligible for refund.")

    checks["currency_matches"] = (
        inp.order_currency is not None
        and (
            inp.requested_currency is None
            or inp.order_currency.upper() == inp.requested_currency.upper()
        )
    )
    if not checks["currency_matches"]:
        reasons.append(
            f"Currency mismatch: order={inp.order_currency}, requested={inp.requested_currency}."
        )

    checks["remaining_balance_sufficient"] = 0 < inp.approved_amount_cents <= remaining_cents
    if not checks["remaining_balance_sufficient"]:
        reasons.append(
            f"Approved amount {inp.approved_amount_cents} {currency} exceeds remaining balance "
            f"({remaining_cents} {currency})."
        )

    if not checks["policy_window_not_expired"]:
        reasons.append("Refund request is outside the applicable policy window.")

    needs_senior = (
        inp.risk_tier == "critical"
        or inp.review_status == "escalated"
        or (
            inp.reviewer_role == "reviewer"
            and inp.approved_amount_cents > inp.reviewer_refund_cap_cents
        )
    )
    if inp.reviewer_role in ("senior_reviewer", "admin"):
        checks["reviewer_role_permitted"] = True
        needs_senior = False
    elif inp.reviewer_role == "reviewer" and not needs_senior:
        checks["reviewer_role_permitted"] = True
    else:
        reasons.append(
            "Senior reviewer or admin authorization required for this risk tier, "
            "escalation state, or amount."
        )

    authorized = all(checks.values())
    return HumanReviewAuthorizationResult(
        authorized=authorized,
        requires_senior_escalation=needs_senior and not checks["reviewer_role_permitted"],
        approved_amount_cents=inp.approved_amount_cents if authorized else 0,
        currency=currency,
        reasons=reasons or ["All deterministic human-review authorization checks passed."],
        rule_checks=checks,
    )
