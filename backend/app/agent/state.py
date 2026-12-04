"""Strongly typed shared state and transition guards for the 9-node LangGraph workflow."""

from typing import Any, TypedDict

from app.core.exceptions import WorkflowTransitionError

ALLOWED_WORKFLOW_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"running", "failed"},
    "running": {"running", "interrupted", "completed", "failed"},
    "interrupted": {"running", "completed", "failed"},
    "failed": {"running"},
    "completed": set(),
}


def validate_workflow_transition(current: str, target: str) -> None:
    """Enforce allowed workflow status transitions."""
    allowed = ALLOWED_WORKFLOW_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise WorkflowTransitionError(
            f"Unauthorized workflow transition from '{current}' to '{target}'."
        )


class InvestigationState(TypedDict, total=False):
    """Shared strongly typed LangGraph state for refund investigations."""

    case_id: str
    customer_id: str | None
    order_id: str | None
    original_request: dict[str, Any]
    classification: dict[str, Any] | None
    gathered_evidence: dict[str, Any] | None
    policy_results: dict[str, Any] | None
    risk_assessment: dict[str, Any] | None
    recommendation: dict[str, Any] | None
    authorization_result: dict[str, Any] | None
    refund_result: dict[str, Any] | None
    human_review_status: dict[str, Any] | None
    notification_status: dict[str, Any] | None
    errors: list[dict[str, Any]]
    workflow_status: str
    node_trace: list[dict[str, Any]]
