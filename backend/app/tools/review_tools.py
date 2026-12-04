"""Controlled human-in-the-loop escalation tool."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.human_review import HumanReview
from app.schemas.tools import EscalateCaseInput, EscalateCaseOutput
from app.services.audit_service import append_audit_log


async def escalate_case(session: AsyncSession, params: EscalateCaseInput) -> EscalateCaseOutput:
    """Create a HumanReview record while preventing duplicate escalations for the same case."""
    existing_review = await session.scalar(
        select(HumanReview)
        .where(HumanReview.case_id == params.case_id)
        .order_by(HumanReview.created_at.desc())
        .limit(1)
    )
    if existing_review is not None:
        return EscalateCaseOutput(
            review_id=existing_review.id,
            status=existing_review.status,
            duplicate_prevented=True,
        )

    review = HumanReview(
        case_id=params.case_id,
        status="pending",
        escalation_reason=params.escalation_reason,
        ai_recommended_action=params.ai_recommended_action,
        ai_recommended_amount_cents=params.ai_recommended_amount_cents,
    )
    session.add(review)
    await session.flush()

    await append_audit_log(
        session,
        actor_type="agent",
        actor_id="queue_for_human",
        action="case_escalated",
        resource_type="human_review",
        resource_id=str(review.id),
        case_id=params.case_id,
        details={"reason": params.escalation_reason},
    )

    return EscalateCaseOutput(
        review_id=review.id,
        status=review.status,
        duplicate_prevented=False,
    )
