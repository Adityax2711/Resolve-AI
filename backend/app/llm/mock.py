"""Deterministic zero-key MockLLMProvider for local development and testing."""

import re
from typing import Any

from app.llm.base import (
    AllowedCategory,
    AllowedRecommendationAction,
    ClassificationOutput,
    LLMProvider,
    RecommendationOutput,
)

_ORDER_REF_PATTERN = re.compile(r"\b(ORD-[A-Z0-9-]+)\b", re.IGNORECASE)
_DOLLAR_AMOUNT_PATTERN = re.compile(r"\$\s*(\d+(?:\.\d{1,2})?)")


class MockLLMProvider(LLMProvider):
    """Deterministic rule-based mock provider.

    Does not call any external model and does not claim to be real AI intelligence.
    Produces repeatable structured outputs for offline development and tests.
    """

    provider_name = "mock"

    async def classify_complaint(
        self,
        *,
        reason_text: str,
        order_ref: str | None = None,
        requested_amount_cents: int | None = None,
        currency: str = "USD",
    ) -> ClassificationOutput:
        """Deterministically classify a complaint using keyword matching."""
        text_lower = reason_text.lower()

        category: AllowedCategory = "other"
        if any(k in text_lower for k in ("damaged", "broken", "cracked", "defective", "shattered")):
            category = "damaged"
        elif any(k in text_lower for k in ("wrong item", "wrong size", "wrong color", "incorrect")):
            category = "wrong_item"
        elif any(k in text_lower for k in ("missing", "not in box", "short shipment")):
            category = "missing_item"
        elif any(k in text_lower for k in ("late", "delayed", "never arrived", "overdue")):
            category = "late_delivery"
        elif any(k in text_lower for k in ("duplicate", "charged twice", "double charge")):
            category = "duplicate_charge"
        elif any(k in text_lower for k in ("changed mind", "no longer need", "unwanted")):
            category = "changed_mind"

        extracted_order_ref = order_ref
        if not extracted_order_ref:
            match = _ORDER_REF_PATTERN.search(reason_text)
            if match:
                extracted_order_ref = match.group(1).upper()

        extracted_amount = requested_amount_cents
        if extracted_amount is None:
            amt_match = _DOLLAR_AMOUNT_PATTERN.search(reason_text)
            if amt_match:
                dollars = float(amt_match.group(1))
                extracted_amount = int(round(dollars * 100))

        missing: list[str] = []
        if not extracted_order_ref:
            missing.append("order_reference")
        if not reason_text.strip():
            missing.append("complaint_details")

        confidence = 0.92 if category != "other" else 0.65
        return ClassificationOutput(
            category=category,
            confidence=confidence,
            summary=f"[MOCK] Classified as '{category}' based on deterministic keyword rules.",
            extracted_order_ref=extracted_order_ref,
            extracted_amount_cents=extracted_amount,
            extracted_currency=currency.upper(),
            missing_information=missing,
            provider_mode="mock_deterministic",
        )

    async def generate_recommendation(
        self,
        *,
        classification: dict[str, Any],
        evidence: dict[str, Any],
        policy_results: dict[str, Any],
        risk_assessment: dict[str, Any],
    ) -> RecommendationOutput:
        """Deterministically produce an advisory recommendation from gathered facts."""
        order = evidence.get("order")
        missing_info: list[str] = list(classification.get("missing_information") or [])
        supporting_evidence: list[str] = []

        if not order:
            if "order_details" not in missing_info:
                missing_info.append("order_details")
            return RecommendationOutput(
                action="NEEDS_MORE_INFORMATION",
                reasoning="[MOCK] Order record could not be located; cannot evaluate eligibility.",
                supporting_evidence=["order_not_found"],
                missing_information=missing_info,
                suggested_amount_cents=None,
                suggested_currency=classification.get("extracted_currency", "USD"),
                provider_mode="mock_deterministic",
            )

        supporting_evidence.append(f"order:{order.get('order_number', 'unknown')}")
        risk_score = int(risk_assessment.get("risk_score", 0))
        risk_tier = str(risk_assessment.get("risk_tier", "low"))
        supporting_evidence.append(f"risk_score:{risk_score}({risk_tier})")

        matched_policies = policy_results.get("matches") or []
        for match in matched_policies[:2]:
            supporting_evidence.append(f"policy:{match.get('slug', 'unknown')}")

        requested_cents = (
            classification.get("extracted_amount_cents")
            or order.get("remaining_refundable_cents")
            or order.get("total_amount_cents")
        )
        currency = str(order.get("currency", "USD"))

        remaining_cents = int(order.get("remaining_refundable_cents", 0))
        policy_eligible = bool(policy_results.get("within_window", True))

        action: AllowedRecommendationAction
        if remaining_cents <= 0 or order.get("status") in ("refunded", "cancelled"):
            action = "NOT_ELIGIBLE"
            reasoning = (
                "[MOCK] Order has no remaining refundable balance or is already refunded/cancelled."
            )
        elif not policy_eligible:
            action = "NOT_ELIGIBLE"
            reasoning = "[MOCK] Request falls outside the applicable refund policy window."
        elif risk_tier in ("high", "critical") or risk_score > 35:
            action = "REQUIRES_HUMAN_REVIEW"
            reasoning = (
                f"[MOCK] Elevated risk ({risk_score}, tier={risk_tier}) requires human review."
            )
        elif requested_cents and int(requested_cents) > 15000:
            action = "REQUIRES_HUMAN_REVIEW"
            reasoning = "[MOCK] Requested amount exceeds $150.00 autonomous review threshold."
        else:
            action = "ELIGIBLE_FOR_AUTOMATIC_REVIEW"
            reasoning = (
                "[MOCK] Order, policy window, and low risk profile align with automatic review."
            )

        return RecommendationOutput(
            action=action,
            reasoning=reasoning,
            supporting_evidence=supporting_evidence,
            missing_information=missing_info,
            suggested_amount_cents=int(requested_cents) if requested_cents is not None else None,
            suggested_currency=currency,
            provider_mode="mock_deterministic",
        )
