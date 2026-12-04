"""Pydantic schemas for refund investigation, status, and human review endpoints."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class InvestigateRefundRequest(BaseModel):
    """Request payload to start a refund investigation workflow."""

    customer_email: EmailStr
    order_ref: str | None = Field(default=None, max_length=128)
    reason_text: str = Field(min_length=5, max_length=4000)
    requested_amount_cents: int | None = Field(default=None, gt=0)
    currency: str = Field(default="USD", min_length=3, max_length=8)
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)
    is_simulation: bool = False


class InvestigateRefundResponse(BaseModel):
    """Response returned when an investigation workflow is created/executed."""

    case_id: uuid.UUID
    case_number: str
    run_id: uuid.UUID
    thread_id: str
    status: str
    workflow_status: str
    idempotent_replay: bool = False


class RefundCaseResponse(BaseModel):
    """Refund case summary and current status."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    case_number: str
    customer_id: uuid.UUID | None = None
    order_id: uuid.UUID | None = None
    submitted_order_ref: str | None = None
    customer_email: str
    reason_text: str
    category: str | None = None
    requested_amount_cents: int | None = None
    approved_amount_cents: int | None = None
    currency: str
    status: str
    priority: str
    langgraph_thread_id: str
    is_simulation: bool
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None = None


class RefundCaseListResponse(BaseModel):
    """Paginated read-only case directory response."""

    items: list[RefundCaseResponse]
    total: int
    limit: int
    offset: int


class RiskAssessmentSummary(BaseModel):
    """Persisted deterministic risk assessment record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    risk_score: int
    risk_tier: str
    fraud_score: float
    risk_factors: list[dict[str, Any]]
    gate_decision: dict[str, Any]
    created_at: datetime


class HumanReviewSummary(BaseModel):
    """Persisted human review record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    escalation_reason: str
    ai_recommended_action: str | None = None
    ai_recommended_amount_cents: int | None = None
    final_approved_amount_cents: int | None = None
    operator_notes: str | None = None
    authorization_consumed: bool
    created_at: datetime
    decided_at: datetime | None = None


class RefundTransactionSummary(BaseModel):
    """Persisted simulated refund transaction record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    idempotency_key: str
    amount_cents: int
    currency: str
    authorization_source: str
    status: str
    created_at: datetime


class CustomerMessageSummary(BaseModel):
    """Persisted customer notification record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    idempotency_key: str
    template_name: str
    recipient_email: str
    subject: str
    delivery_status: str
    sent_at: datetime


class InvestigationDetailResponse(BaseModel):
    """Full investigation findings, evidence, risk, and outcomes for a case."""

    case: RefundCaseResponse
    extracted_entities: dict[str, Any] | None = None
    ai_recommendation: dict[str, Any] | None = None
    risk_assessments: list[RiskAssessmentSummary] = Field(default_factory=list)
    human_reviews: list[HumanReviewSummary] = Field(default_factory=list)
    transactions: list[RefundTransactionSummary] = Field(default_factory=list)
    messages: list[CustomerMessageSummary] = Field(default_factory=list)


class WorkflowStatusResponse(BaseModel):
    """Current workflow execution status for a refund case."""

    case_id: uuid.UUID
    case_status: str
    thread_id: str
    latest_run_id: uuid.UUID | None = None
    workflow_status: str
    step_count: int = 0
    retry_count: int = 0
    error_message: str | None = None


class HumanReviewDecisionRequest(BaseModel):
    """Authenticated reviewer decision to approve, modify, or reject an escalated case."""

    decision: Literal["approved", "approved_modified", "rejected"]
    approved_amount_cents: int | None = Field(default=None, ge=0)
    operator_notes: str = Field(default="", max_length=2000)


class HumanReviewDecisionResponse(BaseModel):
    """Result of submitting a human review decision and resuming the workflow."""

    case_id: uuid.UUID
    review_id: uuid.UUID
    review_status: str
    case_status: str
    workflow_status: str
