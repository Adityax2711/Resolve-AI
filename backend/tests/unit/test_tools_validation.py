"""Unit tests for backend tool input/output Pydantic validation."""

import uuid

import pytest
from pydantic import ValidationError

from app.schemas.tools import (
    CreateRefundInput,
    EscalateCaseInput,
    LookupOrderInput,
    RunFraudCheckInput,
    SendCustomerMessageInput,
)
from app.tools.fraud_tools import run_fraud_check


def test_create_refund_input_rejects_non_positive_amount_and_short_key() -> None:
    with pytest.raises(ValidationError):
        CreateRefundInput(
            case_id=uuid.uuid4(),
            order_id=uuid.uuid4(),
            amount_cents=0,
            currency="USD",
            idempotency_key="valid-key-1234",
            authorization_source="deterministic_gate",
            authorization_ref="gate-ref-123",
        )

    with pytest.raises(ValidationError):
        CreateRefundInput(
            case_id=uuid.uuid4(),
            order_id=uuid.uuid4(),
            amount_cents=1000,
            currency="USD",
            idempotency_key="short",
            authorization_source="deterministic_gate",
            authorization_ref="gate-ref-123",
        )


def test_escalate_and_message_schemas_validate_constraints() -> None:
    with pytest.raises(ValidationError):
        EscalateCaseInput(case_id=uuid.uuid4(), escalation_reason="no")

    with pytest.raises(ValidationError):
        SendCustomerMessageInput(
            case_id=uuid.uuid4(),
            recipient_email="a@b.com",
            template_name="t",
            subject="Hi",
            body="Body",
            idempotency_key="short",
        )

    LookupOrderInput(order_number="ORD-1001")


async def test_run_fraud_check_tool_returns_deterministic_assessment() -> None:
    out = await run_fraud_check(
        RunFraudCheckInput(
            order=None,
            customer=None,
            prior_cases=[],
            requested_amount_cents=5000,
            requested_currency="USD",
            category="damaged",
        )
    )
    assert out.assessment.risk_score == 60
    assert out.assessment.risk_tier == "high"
