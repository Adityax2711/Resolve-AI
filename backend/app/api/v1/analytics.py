"""Database-backed operational analytics endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import DbSession, require_permission
from app.core.permissions import Permission, has_permission
from app.models.user import User
from app.schemas.analytics import (
    InvestigationAnalyticsResponse,
    OverviewAnalyticsResponse,
    RefundAnalyticsResponse,
    ReviewAnalyticsResponse,
    RiskAnalyticsResponse,
)
from app.services.analytics_service import (
    get_investigation_analytics,
    get_overview_analytics,
    get_refund_analytics,
    get_review_analytics,
    get_risk_analytics,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/overview", response_model=OverviewAnalyticsResponse)
async def analytics_overview(
    _user: Annotated[User, Depends(require_permission(Permission.ANALYTICS_READ))],
    session: DbSession,
) -> OverviewAnalyticsResponse:
    """Return high-level refund, investigation, and review KPIs."""
    return await get_overview_analytics(session)


@router.get("/refunds", response_model=RefundAnalyticsResponse)
async def analytics_refunds(
    _user: Annotated[User, Depends(require_permission(Permission.ANALYTICS_READ))],
    session: DbSession,
) -> RefundAnalyticsResponse:
    """Return refund analytics strictly separated by currency."""
    return await get_refund_analytics(session)


@router.get("/risk-distribution", response_model=RiskAnalyticsResponse)
async def analytics_risk(
    _user: Annotated[User, Depends(require_permission(Permission.ANALYTICS_READ))],
    session: DbSession,
) -> RiskAnalyticsResponse:
    """Return risk tier counts, trends, and human-review escalation rates."""
    return await get_risk_analytics(session)


@router.get("/investigations", response_model=InvestigationAnalyticsResponse)
async def analytics_investigations(
    _user: Annotated[User, Depends(require_permission(Permission.ANALYTICS_READ))],
    session: DbSession,
) -> InvestigationAnalyticsResponse:
    """Return LangGraph workflow execution duration, success/failure rates, and errors."""
    return await get_investigation_analytics(session)


@router.get("/reviews", response_model=ReviewAnalyticsResponse)
async def analytics_reviews(
    user: Annotated[User, Depends(require_permission(Permission.ANALYTICS_READ))],
    session: DbSession,
) -> ReviewAnalyticsResponse:
    """Return human review metrics (workload restricted to reviewer+ roles)."""
    include_workload = has_permission(user.role, Permission.REVIEW_QUEUE_READ)
    return await get_review_analytics(session, include_workload=include_workload)
