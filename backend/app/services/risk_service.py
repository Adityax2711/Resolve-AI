"""Deterministic Python risk scoring and fraud indicator engine.

All scoring is rule-based, avoids double counting, uses mutually exclusive
amount bands, caps the final score at 100, and handles missing data explicitly.
The LLM must NEVER invent fraud findings.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

RiskTier = Literal["low", "medium", "high", "critical"]


class RiskFactor(BaseModel):
    """Single deterministic risk factor contributing to the total score."""

    code: str
    description: str
    points: int = Field(ge=0, le=100)
    severity: RiskTier


class RiskAssessmentResult(BaseModel):
    """Output of deterministic risk evaluation."""

    risk_score: int = Field(ge=0, le=100)
    risk_tier: RiskTier
    fraud_score: float = Field(ge=0.0, le=1.0)
    factors: list[RiskFactor] = Field(default_factory=list)
    missing_signals: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class RiskEvaluationInput:
    """Normalized inputs for deterministic risk calculation."""

    order_found: bool
    order_status: str | None
    order_total_cents: int | None
    order_refunded_cents: int
    requested_amount_cents: int | None
    order_currency: str | None
    requested_currency: str | None
    customer_found: bool
    customer_tier: str | None
    account_age_days: int | None
    prior_refund_cases_count: int
    prior_approved_refunds_count: int
    days_since_delivery: int | None
    category: str


def _classify_risk_tier(score: int) -> RiskTier:
    if score >= 75:
        return "critical"
    if score >= 50:
        return "high"
    if score >= 25:
        return "medium"
    return "low"


def evaluate_risk(data: RiskEvaluationInput) -> RiskAssessmentResult:
    """Calculate deterministic risk score (0-100) without double counting."""
    factors: list[RiskFactor] = []
    missing_signals: list[str] = []

    # 1. Missing core evidence (explicitly penalized once)
    if not data.order_found:
        missing_signals.append("order_record")
        factors.append(
            RiskFactor(
                code="MISSING_ORDER",
                description="Order record could not be verified.",
                points=40,
                severity="high",
            )
        )
    if not data.customer_found:
        missing_signals.append("customer_record")
        factors.append(
            RiskFactor(
                code="MISSING_CUSTOMER",
                description="Customer profile could not be verified.",
                points=20,
                severity="medium",
            )
        )

    # 2. Customer tier & account age (mutually exclusive tier check; age only if not flagged)
    if data.customer_tier == "flagged":
        factors.append(
            RiskFactor(
                code="FLAGGED_CUSTOMER",
                description="Customer account is flagged for prior abuse.",
                points=45,
                severity="critical",
            )
        )
    elif data.account_age_days is not None and data.account_age_days < 30:
        factors.append(
            RiskFactor(
                code="NEW_ACCOUNT",
                description=f"Customer account is {data.account_age_days} days old (< 30 days).",
                points=20,
                severity="medium",
            )
        )

    # 3. Prior refund velocity (mutually exclusive bands)
    if data.prior_approved_refunds_count >= 3:
        factors.append(
            RiskFactor(
                code="HIGH_REFUND_VELOCITY",
                description=(
                    f"Customer has {data.prior_approved_refunds_count} prior approved refunds."
                ),
                points=25,
                severity="high",
            )
        )
    elif data.prior_refund_cases_count >= 2:
        factors.append(
            RiskFactor(
                code="REPEAT_REFUND_REQUESTS",
                description=f"Customer has {data.prior_refund_cases_count} prior refund cases.",
                points=10,
                severity="low",
            )
        )

    # 4. Mutually exclusive requested amount bands (in minor units)
    amount = data.requested_amount_cents
    if amount is None:
        missing_signals.append("requested_amount_cents")
    elif amount > 50000:
        factors.append(
            RiskFactor(
                code="AMOUNT_BAND_VERY_HIGH",
                description="Requested refund exceeds 50000 minor units.",
                points=25,
                severity="high",
            )
        )
    elif amount > 15000:
        factors.append(
            RiskFactor(
                code="AMOUNT_BAND_ELEVATED",
                description="Requested refund is between 15001 and 50000 minor units.",
                points=12,
                severity="medium",
            )
        )

    # 5. Order / currency / status inconsistencies (mutually exclusive checks)
    if (
        data.order_found
        and data.order_currency
        and data.requested_currency
        and data.order_currency.upper() != data.requested_currency.upper()
    ):
        factors.append(
            RiskFactor(
                code="CURRENCY_MISMATCH",
                description=(
                    f"Requested currency {data.requested_currency} does not match "
                    f"order currency {data.order_currency}."
                ),
                points=30,
                severity="high",
            )
        )

    if data.order_found and data.order_refunded_cents > 0:
        factors.append(
            RiskFactor(
                code="PRIOR_ORDER_REFUND",
                description="Order already has a prior refund recorded.",
                points=15,
                severity="medium",
            )
        )

    if data.order_found and data.order_status == "in_transit" and data.category == "damaged":
        factors.append(
            RiskFactor(
                code="STATUS_CLAIM_CONFLICT",
                description="Damaged item claimed while order is still in transit.",
                points=20,
                severity="medium",
            )
        )

    if data.days_since_delivery is None and data.order_found and data.order_status == "delivered":
        missing_signals.append("delivered_at")

    raw_score = sum(f.points for f in factors)
    final_score = min(100, raw_score)
    tier = _classify_risk_tier(final_score)
    fraud_score = round(final_score / 100.0, 4)

    return RiskAssessmentResult(
        risk_score=final_score,
        risk_tier=tier,
        fraud_score=fraud_score,
        factors=factors,
        missing_signals=missing_signals,
    )


def compute_days_since_delivery(
    delivered_at: datetime | None,
    *,
    now: datetime | None = None,
) -> int | None:
    """Compute whole days elapsed since delivery in UTC."""
    if delivered_at is None:
        return None
    ref_now = now or datetime.now(UTC)
    delivered_utc = (
        delivered_at.replace(tzinfo=UTC) if delivered_at.tzinfo is None else delivered_at
    )
    delta = ref_now - delivered_utc
    return max(0, delta.days)


def build_risk_input_from_records(
    *,
    order: dict[str, Any] | None,
    customer: dict[str, Any] | None,
    prior_cases: list[dict[str, Any]],
    requested_amount_cents: int | None,
    requested_currency: str | None,
    category: str,
) -> RiskEvaluationInput:
    """Construct RiskEvaluationInput from serialized evidence dictionaries."""
    delivered_at_raw = order.get("delivered_at") if order else None
    delivered_at: datetime | None = None
    if isinstance(delivered_at_raw, str) and delivered_at_raw:
        delivered_at = datetime.fromisoformat(delivered_at_raw)
    elif isinstance(delivered_at_raw, datetime):
        delivered_at = delivered_at_raw

    prior_approved = sum(
        1 for c in prior_cases if c.get("status") in ("AUTO_RESOLVED", "HUMAN_RESOLVED")
    )

    return RiskEvaluationInput(
        order_found=order is not None,
        order_status=str(order["status"]) if order and order.get("status") else None,
        order_total_cents=int(order["total_amount_cents"]) if order else None,
        order_refunded_cents=int(order.get("refunded_amount_cents", 0)) if order else 0,
        requested_amount_cents=requested_amount_cents,
        order_currency=str(order.get("currency")) if order and order.get("currency") else None,
        requested_currency=requested_currency,
        customer_found=customer is not None,
        customer_tier=str(customer.get("tier")) if customer and customer.get("tier") else None,
        account_age_days=(
            int(customer["account_age_days"])
            if customer and customer.get("account_age_days") is not None
            else None
        ),
        prior_refund_cases_count=len(prior_cases),
        prior_approved_refunds_count=prior_approved,
        days_since_delivery=compute_days_since_delivery(delivered_at),
        category=category,
    )
