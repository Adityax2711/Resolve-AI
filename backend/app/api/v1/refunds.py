"""Refund investigation, status, retry, and human review API endpoints."""

import uuid
from typing import cast

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import AnalystUser, DbSession, ReviewerUser
from app.core.database import AsyncSessionLocal
from app.core.exceptions import (
    AuthorizationError,
    EntityNotFoundError,
    RefundAuthorizationError,
    WorkflowTransitionError,
)
from app.models.agent_run import AgentRun
from app.models.customer_message import CustomerMessage
from app.models.human_review import HumanReview
from app.models.refund_case import RefundCase
from app.models.refund_transaction import RefundTransaction
from app.models.risk_assessment import RiskAssessment
from app.schemas.refund import (
    CustomerMessageSummary,
    HumanReviewDecisionRequest,
    HumanReviewDecisionResponse,
    HumanReviewSummary,
    InvestigateRefundRequest,
    InvestigateRefundResponse,
    InvestigationDetailResponse,
    RefundCaseResponse,
    RefundTransactionSummary,
    RiskAssessmentSummary,
    WorkflowStatusResponse,
)
from app.services.investigation_service import (
    retry_investigation,
    start_investigation,
    submit_human_review_decision,
)

router = APIRouter(prefix="/refunds", tags=["refunds"])


def _get_session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    factory = getattr(request.app.state, "db_session_factory", None)
    if factory is not None:
        return cast(async_sessionmaker[AsyncSession], factory)
    return AsyncSessionLocal


def _get_database_url(request: Request) -> str | None:
    return cast(str | None, getattr(request.app.state, "database_url", None))


@router.post(
    "/investigate",
    response_model=InvestigateRefundResponse,
    status_code=status.HTTP_201_CREATED,
)
async def investigate_refund(
    request: Request,
    payload: InvestigateRefundRequest,
    current_user: AnalystUser,
) -> InvestigateRefundResponse:
    """Create a refund investigation case and run the 9-node LangGraph workflow."""
    session_factory = _get_session_factory(request)
    case, run, is_replay = await start_investigation(
        session_factory,
        request=payload,
        actor_id=str(current_user.id),
        database_url=_get_database_url(request),
    )
    return InvestigateRefundResponse(
        case_id=case.id,
        case_number=case.case_number,
        run_id=run.id,
        thread_id=case.langgraph_thread_id,
        status=case.status,
        workflow_status=run.status,
        idempotent_replay=is_replay,
    )


@router.get("/{case_id}", response_model=RefundCaseResponse)
async def get_refund_case(
    case_id: uuid.UUID,
    _current_user: AnalystUser,
    session: DbSession,
) -> RefundCaseResponse:
    """Retrieve refund case details and current status."""
    case = await session.scalar(select(RefundCase).where(RefundCase.id == case_id))
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Refund case not found")
    return RefundCaseResponse.model_validate(case)


@router.get("/{case_id}/investigation", response_model=InvestigationDetailResponse)
async def get_refund_investigation(
    case_id: uuid.UUID,
    _current_user: AnalystUser,
    session: DbSession,
) -> InvestigationDetailResponse:
    """Retrieve full investigation results, evidence, risk assessments, and outcomes."""
    case = await session.scalar(select(RefundCase).where(RefundCase.id == case_id))
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Refund case not found")

    risks = (
        await session.execute(
            select(RiskAssessment)
            .where(RiskAssessment.case_id == case.id)
            .order_by(RiskAssessment.created_at.asc())
        )
    ).scalars().all()
    reviews = (
        await session.execute(
            select(HumanReview)
            .where(HumanReview.case_id == case.id)
            .order_by(HumanReview.created_at.asc())
        )
    ).scalars().all()
    txs = (
        await session.execute(
            select(RefundTransaction)
            .where(RefundTransaction.case_id == case.id)
            .order_by(RefundTransaction.created_at.asc())
        )
    ).scalars().all()
    msgs = (
        await session.execute(
            select(CustomerMessage)
            .where(CustomerMessage.case_id == case.id)
            .order_by(CustomerMessage.sent_at.asc())
        )
    ).scalars().all()

    return InvestigationDetailResponse(
        case=RefundCaseResponse.model_validate(case),
        extracted_entities=case.extracted_entities,
        ai_recommendation=case.ai_recommendation,
        risk_assessments=[RiskAssessmentSummary.model_validate(r) for r in risks],
        human_reviews=[HumanReviewSummary.model_validate(r) for r in reviews],
        transactions=[RefundTransactionSummary.model_validate(t) for t in txs],
        messages=[CustomerMessageSummary.model_validate(m) for m in msgs],
    )


@router.get("/{case_id}/status", response_model=WorkflowStatusResponse)
async def get_refund_workflow_status(
    case_id: uuid.UUID,
    _current_user: AnalystUser,
    session: DbSession,
) -> WorkflowStatusResponse:
    """Retrieve workflow execution status for a refund case."""
    case = await session.scalar(select(RefundCase).where(RefundCase.id == case_id))
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Refund case not found")

    latest_run = await session.scalar(
        select(AgentRun)
        .where(AgentRun.case_id == case.id)
        .order_by(AgentRun.started_at.desc())
        .limit(1)
    )
    return WorkflowStatusResponse(
        case_id=case.id,
        case_status=case.status,
        thread_id=case.langgraph_thread_id,
        latest_run_id=latest_run.id if latest_run else None,
        workflow_status=latest_run.status if latest_run else "pending",
        step_count=latest_run.step_count if latest_run else 0,
        retry_count=latest_run.retry_count if latest_run else 0,
        error_message=latest_run.error_message if latest_run else None,
    )


@router.post("/{case_id}/retry", response_model=InvestigateRefundResponse)
async def retry_refund_investigation(
    request: Request,
    case_id: uuid.UUID,
    current_user: AnalystUser,
) -> InvestigateRefundResponse:
    """Safely retry an eligible failed refund investigation workflow."""
    session_factory = _get_session_factory(request)
    try:
        case, run = await retry_investigation(
            session_factory,
            case_id=case_id,
            actor_id=str(current_user.id),
            database_url=_get_database_url(request),
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WorkflowTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return InvestigateRefundResponse(
        case_id=case.id,
        case_number=case.case_number,
        run_id=run.id,
        thread_id=case.langgraph_thread_id,
        status=case.status,
        workflow_status=run.status,
        idempotent_replay=False,
    )


@router.post("/{case_id}/review", response_model=HumanReviewDecisionResponse)
async def submit_case_review(
    request: Request,
    case_id: uuid.UUID,
    payload: HumanReviewDecisionRequest,
    reviewer: ReviewerUser,
) -> HumanReviewDecisionResponse:
    """Submit an authenticated human review decision and resume the workflow checkpoint."""
    session_factory = _get_session_factory(request)
    try:
        case, review, run = await submit_human_review_decision(
            session_factory,
            case_id=case_id,
            reviewer=reviewer,
            decision_req=payload,
            database_url=_get_database_url(request),
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WorkflowTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except AuthorizationError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RefundAuthorizationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    return HumanReviewDecisionResponse(
        case_id=case.id,
        review_id=review.id,
        review_status=review.status,
        case_status=case.status,
        workflow_status=run.status,
    )
