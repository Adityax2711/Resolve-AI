"""Human-in-the-loop review queue, inspection, assignment, and decision endpoints."""

import uuid
from datetime import datetime
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import DbSession, require_permission
from app.core.database import AsyncSessionLocal
from app.core.exceptions import (
    AuthorizationError,
    EntityNotFoundError,
    RefundAuthorizationError,
    WorkflowTransitionError,
)
from app.core.permissions import Permission
from app.models.user import User
from app.schemas.review import (
    ReviewActionResponse,
    ReviewApproveRequest,
    ReviewAssignRequest,
    ReviewDetailResponse,
    ReviewEscalateRequest,
    ReviewMoreInfoRequest,
    ReviewQueueResponse,
    ReviewRejectRequest,
)
from app.services.review_service import (
    approve_review,
    assign_review,
    escalate_review,
    get_review_detail,
    list_reviews,
    reject_review,
    request_more_information,
)

router = APIRouter(prefix="/reviews", tags=["reviews"])


def _get_session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    factory = getattr(request.app.state, "db_session_factory", None)
    if factory is not None:
        return cast(async_sessionmaker[AsyncSession], factory)
    return AsyncSessionLocal


def _get_database_url(request: Request) -> str | None:
    return cast(str | None, getattr(request.app.state, "database_url", None))


@router.get("", response_model=ReviewQueueResponse)
async def get_review_queue(
    _reviewer: Annotated[User, Depends(require_permission(Permission.REVIEW_QUEUE_READ))],
    session: DbSession,
    status_filter: Annotated[str | None, Query(alias="status", max_length=24)] = None,
    risk_tier: Annotated[str | None, Query(max_length=16)] = None,
    assigned_to: Annotated[uuid.UUID | None, Query()] = None,
    created_from: Annotated[datetime | None, Query()] = None,
    created_to: Annotated[datetime | None, Query()] = None,
    sort_by: Annotated[str, Query(pattern="^(created_at|priority)$")] = "created_at",
    sort_dir: Annotated[str, Query(pattern="^(asc|desc)$")] = "desc",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReviewQueueResponse:
    """List human reviews with SQL-level filtering, sorting, and pagination."""
    return await list_reviews(
        session,
        status_filter=status_filter,
        risk_tier=risk_tier,
        assigned_to=assigned_to,
        created_from=created_from,
        created_to=created_to,
        sort_by=sort_by,
        sort_dir=sort_dir,
        limit=limit,
        offset=offset,
    )


@router.get("/{review_id}", response_model=ReviewDetailResponse)
async def get_review(
    review_id: uuid.UUID,
    reviewer: Annotated[User, Depends(require_permission(Permission.REVIEW_QUEUE_READ))],
    session: DbSession,
) -> ReviewDetailResponse:
    """Inspect full evidence, risk factors, AI recommendation, and deterministic gate decision."""
    try:
        return await get_review_detail(session, review_id=review_id, viewer=reviewer)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{review_id}/assign", response_model=ReviewActionResponse)
async def assign_review_endpoint(
    review_id: uuid.UUID,
    payload: ReviewAssignRequest,
    reviewer: Annotated[User, Depends(require_permission(Permission.REVIEW_ASSIGN))],
    session: DbSession,
) -> ReviewActionResponse:
    """Assign or claim a human review."""
    try:
        return await assign_review(
            session,
            review_id=review_id,
            actor=reviewer,
            assignee_id=payload.assignee_id,
            reason=payload.reason,
            expected_version=payload.expected_version,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AuthorizationError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except WorkflowTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/{review_id}/approve", response_model=ReviewActionResponse)
async def approve_review_endpoint(
    request: Request,
    review_id: uuid.UUID,
    payload: ReviewApproveRequest,
    reviewer: Annotated[User, Depends(require_permission(Permission.REVIEW_DECIDE))],
) -> ReviewActionResponse:
    """Approve a review after deterministic revalidation and resume LangGraph execution."""
    try:
        return await approve_review(
            _get_session_factory(request),
            review_id=review_id,
            reviewer=reviewer,
            approved_amount_cents=payload.approved_amount_cents,
            reason=payload.reason,
            operator_notes=payload.operator_notes,
            expected_version=payload.expected_version,
            database_url=_get_database_url(request),
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AuthorizationError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except WorkflowTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except RefundAuthorizationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.post("/{review_id}/reject", response_model=ReviewActionResponse)
async def reject_review_endpoint(
    request: Request,
    review_id: uuid.UUID,
    payload: ReviewRejectRequest,
    reviewer: Annotated[User, Depends(require_permission(Permission.REVIEW_DECIDE))],
) -> ReviewActionResponse:
    """Reject a review and resume LangGraph to notify the customer."""
    try:
        return await reject_review(
            _get_session_factory(request),
            review_id=review_id,
            reviewer=reviewer,
            reason=payload.reason,
            operator_notes=payload.operator_notes,
            expected_version=payload.expected_version,
            database_url=_get_database_url(request),
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AuthorizationError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except WorkflowTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/{review_id}/request-information", response_model=ReviewActionResponse)
async def request_information_endpoint(
    review_id: uuid.UUID,
    payload: ReviewMoreInfoRequest,
    reviewer: Annotated[User, Depends(require_permission(Permission.REVIEW_REQUEST_INFO))],
    session: DbSession,
) -> ReviewActionResponse:
    """Request additional information from the customer while keeping workflow paused."""
    try:
        return await request_more_information(
            session,
            review_id=review_id,
            reviewer=reviewer,
            reason=payload.reason,
            customer_prompt=payload.customer_prompt,
            expected_version=payload.expected_version,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WorkflowTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/{review_id}/escalate", response_model=ReviewActionResponse)
async def escalate_review_endpoint(
    review_id: uuid.UUID,
    payload: ReviewEscalateRequest,
    reviewer: Annotated[User, Depends(require_permission(Permission.REVIEW_ESCALATE))],
    session: DbSession,
) -> ReviewActionResponse:
    """Escalate a human review to a senior reviewer or administrator."""
    try:
        return await escalate_review(
            session,
            review_id=review_id,
            reviewer=reviewer,
            reason=payload.reason,
            target_role=payload.target_role,
            expected_version=payload.expected_version,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WorkflowTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
