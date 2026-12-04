"""Validated Pydantic input and output schemas for the seven backend tools."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.services.risk_service import RiskAssessmentResult


class LookupOrderInput(BaseModel):
    """Input for lookup_order tool."""

    order_id: uuid.UUID | None = None
    order_number: str | None = Field(default=None, max_length=64)
    customer_email: str | None = Field(default=None, max_length=255)


class OrderRecordDTO(BaseModel):
    """Structured order details returned by lookup_order."""

    id: uuid.UUID
    order_number: str
    customer_id: uuid.UUID
    status: str
    total_amount_cents: int
    refunded_amount_cents: int
    remaining_refundable_cents: int
    currency: str
    items: list[dict[str, Any]]
    ordered_at: datetime
    delivered_at: datetime | None = None


class LookupOrderOutput(BaseModel):
    """Output for lookup_order tool."""

    found: bool
    order: OrderRecordDTO | None = None
    message: str = ""


class CustomerHistoryInput(BaseModel):
    """Input for get_customer_history tool."""

    customer_id: uuid.UUID | None = None
    customer_email: str | None = Field(default=None, max_length=255)
    exclude_case_id: uuid.UUID | None = None


class CustomerProfileDTO(BaseModel):
    """Structured customer profile."""

    id: uuid.UUID
    external_id: str
    email: str
    full_name: str
    tier: str
    account_age_days: int
    lifetime_orders_count: int
    lifetime_spend_cents: int


class PriorCaseSummaryDTO(BaseModel):
    """Summary of a prior refund case for a customer."""

    id: uuid.UUID
    case_number: str
    order_id: uuid.UUID | None = None
    category: str | None = None
    requested_amount_cents: int | None = None
    approved_amount_cents: int | None = None
    currency: str
    status: str
    created_at: datetime


class CustomerHistoryOutput(BaseModel):
    """Output for get_customer_history tool."""

    found: bool
    customer: CustomerProfileDTO | None = None
    prior_cases: list[PriorCaseSummaryDTO] = Field(default_factory=list)


class RunFraudCheckInput(BaseModel):
    """Input for run_fraud_check tool."""

    order: dict[str, Any] | None = None
    customer: dict[str, Any] | None = None
    prior_cases: list[dict[str, Any]] = Field(default_factory=list)
    requested_amount_cents: int | None = Field(default=None, gt=0)
    requested_currency: str | None = Field(default=None, min_length=3, max_length=8)
    category: str = "other"


class RunFraudCheckOutput(BaseModel):
    """Output for run_fraud_check tool."""

    assessment: RiskAssessmentResult


class SearchRefundPolicyInput(BaseModel):
    """Input for search_refund_policy tool."""

    query: str = Field(default="", max_length=300)
    category: str | None = Field(default=None, max_length=64)
    top_k: int = Field(default=3, ge=1, le=10)


class PolicyPassageDTO(BaseModel):
    """Relevant policy passage and metadata."""

    id: uuid.UUID
    slug: str
    title: str
    category: str
    version: str
    passage: str
    score: float
    metadata: dict[str, Any]


class SearchRefundPolicyOutput(BaseModel):
    """Output for search_refund_policy tool."""

    retrieval_mode: str
    matches: list[PolicyPassageDTO] = Field(default_factory=list)


class CreateRefundInput(BaseModel):
    """Input for create_refund tool."""

    case_id: uuid.UUID
    order_id: uuid.UUID
    amount_cents: int = Field(gt=0)
    currency: str = Field(min_length=3, max_length=8)
    idempotency_key: str = Field(min_length=8, max_length=128)
    authorization_source: Literal["deterministic_gate", "human_review"]
    authorization_ref: str = Field(min_length=4, max_length=128)


class CreateRefundOutput(BaseModel):
    """Output for create_refund tool."""

    transaction_id: uuid.UUID
    idempotency_key: str
    amount_cents: int
    currency: str
    status: str
    idempotent_replay: bool = False


class EscalateCaseInput(BaseModel):
    """Input for escalate_case tool."""

    case_id: uuid.UUID
    escalation_reason: str = Field(min_length=3, max_length=2000)
    ai_recommended_action: str | None = Field(default=None, max_length=32)
    ai_recommended_amount_cents: int | None = Field(default=None, ge=0)


class EscalateCaseOutput(BaseModel):
    """Output for escalate_case tool."""

    review_id: uuid.UUID
    status: str
    duplicate_prevented: bool = False


class SendCustomerMessageInput(BaseModel):
    """Input for send_customer_message tool."""

    case_id: uuid.UUID
    recipient_email: str = Field(min_length=3, max_length=255)
    template_name: str = Field(min_length=2, max_length=64)
    subject: str = Field(min_length=2, max_length=255)
    body: str = Field(min_length=2, max_length=5000)
    idempotency_key: str = Field(min_length=8, max_length=128)


class SendCustomerMessageOutput(BaseModel):
    """Output for send_customer_message tool."""

    message_id: uuid.UUID
    idempotency_key: str
    delivery_status: str
    idempotent_replay: bool = False
