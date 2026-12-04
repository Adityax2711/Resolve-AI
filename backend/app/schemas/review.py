"""Pydantic schemas for human-in-the-loop review queue, inspection, and decisions."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ReviewQueueItem(BaseModel):
    """Single item in the human review queue."""

    review_id: uuid.UUID
    case_id: uuid.UUID
    case_number: str
    case_status: str
    priority: str
    category: str | None = None
    requested_amount_cents: int | None = None
    currency: str
    review_status: str
    escalation_reason: str
    escalated_to_role: str | None = None
    assigned_to: uuid.UUID | None = None
    risk_score: int | None = None
    risk_tier: str | None = None
    ai_recommended_action: str | None = None
    version: int
    created_at: datetime


class ReviewQueueResponse(BaseModel):
    """Paginated human review queue response."""

    items: list[ReviewQueueItem]
    total: int
    limit: int
    offset: int


class ReviewEventDTO(BaseModel):
    """Review lifecycle transition event."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    review_id: uuid.UUID
    case_id: uuid.UUID
    actor_id: uuid.UUID | None = None
    action: str
    previous_status: str
    new_status: str
    reason: str | None = None
    notes: str | None = None
    created_at: datetime


class ReviewDetailResponse(BaseModel):
    """Complete evidence and decision context for a human reviewer."""

    review_id: uuid.UUID
    review_status: str
    escalation_reason: str
    escalated_to_role: str | None = None
    assigned_to: uuid.UUID | None = None
    decided_by: uuid.UUID | None = None
    decision_reason: str | None = None
    operator_notes: str | None = None
    final_approved_amount_cents: int | None = None
    authorization_consumed: bool
    version: int
    created_at: datetime
    decided_at: datetime | None = None

    case: dict[str, Any]
    customer: dict[str, Any] | None = None
    order: dict[str, Any] | None = None
    ai_classification: dict[str, Any] | None = None
    ai_recommendation: dict[str, Any] | None = None
    policy_evidence: list[dict[str, Any]] = Field(default_factory=list)
    risk_assessment: dict[str, Any] | None = None
    deterministic_authorization_decision: dict[str, Any] | None = None
    review_events: list[ReviewEventDTO] = Field(default_factory=list)
    transactions: list[dict[str, Any]] = Field(default_factory=list)
    audit_history: list[dict[str, Any]] = Field(default_factory=list)


class ReviewAssignRequest(BaseModel):
    """Assign or reassign a human review to an operator."""

    model_config = ConfigDict(extra="forbid")

    assignee_id: uuid.UUID | None = None
    reason: str = Field(default="Reviewer assignment", min_length=3, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)


class ReviewApproveRequest(BaseModel):
    """Approve (or modify amount and approve) a human review."""

    model_config = ConfigDict(extra="forbid")

    approved_amount_cents: int | None = Field(default=None, gt=0)
    reason: str = Field(min_length=5, max_length=1000)
    operator_notes: str = Field(default="", max_length=2000)
    expected_version: int | None = Field(default=None, ge=1)


class ReviewRejectRequest(BaseModel):
    """Reject a refund request during human review."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=5, max_length=1000)
    operator_notes: str = Field(default="", max_length=2000)
    expected_version: int | None = Field(default=None, ge=1)


class ReviewMoreInfoRequest(BaseModel):
    """Request additional information from the customer without authorizing a refund."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=5, max_length=1000)
    customer_prompt: str = Field(min_length=5, max_length=2000)
    expected_version: int | None = Field(default=None, ge=1)


class ReviewEscalateRequest(BaseModel):
    """Escalate a review to a senior reviewer."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=5, max_length=1000)
    target_role: Literal["senior_reviewer", "admin"] = "senior_reviewer"
    expected_version: int | None = Field(default=None, ge=1)


class ReviewActionResponse(BaseModel):
    """Response returned after any review lifecycle action."""

    review_id: uuid.UUID
    case_id: uuid.UUID
    review_status: str
    case_status: str
    workflow_status: str
    version: int
    idempotent_replay: bool = False
    final_approved_amount_cents: int | None = None
