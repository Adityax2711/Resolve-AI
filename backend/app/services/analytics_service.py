"""Database-backed analytics service using real PostgreSQL aggregations."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent_run import AgentRun
from app.models.human_review import HumanReview
from app.models.refund_case import RefundCase
from app.models.refund_transaction import RefundTransaction
from app.models.risk_assessment import RiskAssessment
from app.schemas.analytics import (
    CurrencyAmountBreakdown,
    InvestigationAnalyticsResponse,
    OverviewAnalyticsResponse,
    RefundAnalyticsResponse,
    RefundTrendPoint,
    ReviewAnalyticsResponse,
    ReviewerWorkloadItem,
    RiskAnalyticsResponse,
    RiskHumanReviewRate,
    RiskTrendPoint,
)
from app.services.review_service import ACTIVE_REVIEW_STATUSES, TERMINAL_REVIEW_STATUSES


async def get_overview_analytics(session: AsyncSession) -> OverviewAnalyticsResponse:
    """Compute platform overview metrics directly from PostgreSQL tables."""
    total_cases = int((await session.scalar(select(func.count(RefundCase.id)))) or 0)
    approved_cases = int(
        (
            await session.scalar(
                select(func.count(RefundCase.id)).where(
                    RefundCase.status.in_(("AUTO_RESOLVED", "HUMAN_RESOLVED"))
                )
            )
        )
        or 0
    )
    rejected_cases = int(
        (
            await session.scalar(
                select(func.count(RefundCase.id)).where(RefundCase.status == "REJECTED")
            )
        )
        or 0
    )
    pending_reviews = int(
        (
            await session.scalar(
                select(func.count(HumanReview.id)).where(
                    HumanReview.status.in_(ACTIVE_REVIEW_STATUSES)
                )
            )
        )
        or 0
    )
    completed_inv = int(
        (
            await session.scalar(
                select(func.count(AgentRun.id)).where(AgentRun.status == "completed")
            )
        )
        or 0
    )
    failed_inv = int(
        (
            await session.scalar(
                select(func.count(AgentRun.id)).where(AgentRun.status == "failed")
            )
        )
        or 0
    )
    auto_auth_count = int(
        (
            await session.scalar(
                select(func.count(RefundTransaction.id)).where(
                    RefundTransaction.authorization_source == "deterministic_gate",
                    RefundTransaction.status == "completed",
                )
            )
        )
        or 0
    )
    human_reviewed_count = int(
        (
            await session.scalar(
                select(func.count(HumanReview.id)).where(
                    HumanReview.status.in_(TERMINAL_REVIEW_STATUSES)
                )
            )
        )
        or 0
    )

    currency_rows = (
        await session.execute(
            select(
                RefundTransaction.currency,
                func.coalesce(func.sum(RefundTransaction.amount_cents), 0),
                func.count(RefundTransaction.id),
            )
            .where(RefundTransaction.status == "completed")
            .group_by(RefundTransaction.currency)
            .order_by(RefundTransaction.currency.asc())
        )
    ).all()
    currency_totals = [
        CurrencyAmountBreakdown(
            currency=str(row[0]),
            total_amount_cents=int(row[1]),
            transaction_count=int(row[2]),
        )
        for row in currency_rows
    ]

    avg_dur = await session.scalar(
        select(
            func.avg(func.extract("epoch", AgentRun.completed_at - AgentRun.started_at))
        ).where(AgentRun.completed_at.is_not(None))
    )

    return OverviewAnalyticsResponse(
        total_cases=total_cases,
        approved_cases=approved_cases,
        rejected_cases=rejected_cases,
        pending_human_reviews=pending_reviews,
        completed_investigations=completed_inv,
        failed_investigations=failed_inv,
        auto_authorized_count=auto_auth_count,
        human_reviewed_count=human_reviewed_count,
        simulated_refund_totals_by_currency=currency_totals,
        avg_investigation_duration_seconds=(
            round(float(avg_dur), 4) if avg_dur is not None else None
        ),
    )


async def get_refund_analytics(session: AsyncSession) -> RefundAnalyticsResponse:
    """Compute refund analytics strictly separated by currency."""
    status_rows = (
        await session.execute(
            select(RefundTransaction.status, func.count(RefundTransaction.id)).group_by(
                RefundTransaction.status
            )
        )
    ).all()
    counts_by_status = {str(r[0]): int(r[1]) for r in status_rows}

    currency_rows = (
        await session.execute(
            select(
                RefundTransaction.currency,
                func.coalesce(func.sum(RefundTransaction.amount_cents), 0),
                func.count(RefundTransaction.id),
            )
            .where(RefundTransaction.status == "completed")
            .group_by(RefundTransaction.currency)
            .order_by(RefundTransaction.currency.asc())
        )
    ).all()
    amounts_by_currency = [
        CurrencyAmountBreakdown(
            currency=str(r[0]),
            total_amount_cents=int(r[1]),
            transaction_count=int(r[2]),
        )
        for r in currency_rows
    ]

    day_expr = func.date_trunc("day", RefundTransaction.created_at)
    trend_rows = (
        await session.execute(
            select(
                day_expr.label("day"),
                RefundTransaction.currency,
                func.count(RefundTransaction.id),
                func.coalesce(func.sum(RefundTransaction.amount_cents), 0),
            )
            .where(RefundTransaction.status == "completed")
            .group_by(day_expr, RefundTransaction.currency)
            .order_by(day_expr.asc(), RefundTransaction.currency.asc())
        )
    ).all()
    trends = [
        RefundTrendPoint(
            date=r[0].date().isoformat() if isinstance(r[0], datetime) else str(r[0])[:10],
            currency=str(r[1]),
            transaction_count=int(r[2]),
            total_amount_cents=int(r[3]),
        )
        for r in trend_rows
    ]

    return RefundAnalyticsResponse(
        counts_by_status=counts_by_status,
        amounts_by_currency=amounts_by_currency,
        trends_over_time=trends,
        successful_refunds=counts_by_status.get("completed", 0),
        failed_refund_attempts=counts_by_status.get("failed", 0),
    )


async def get_risk_analytics(session: AsyncSession) -> RiskAnalyticsResponse:
    """Compute risk tier counts, time distribution, and human-review escalation rate."""
    tier_rows = (
        await session.execute(
            select(RiskAssessment.risk_tier, func.count(RiskAssessment.id)).group_by(
                RiskAssessment.risk_tier
            )
        )
    ).all()
    tier_counts = {str(r[0]): int(r[1]) for r in tier_rows}

    day_expr = func.date_trunc("day", RiskAssessment.created_at)
    trend_rows = (
        await session.execute(
            select(
                day_expr.label("day"),
                RiskAssessment.risk_tier,
                func.count(RiskAssessment.id),
            )
            .group_by(day_expr, RiskAssessment.risk_tier)
            .order_by(day_expr.asc(), RiskAssessment.risk_tier.asc())
        )
    ).all()
    distribution_over_time = [
        RiskTrendPoint(
            date=r[0].date().isoformat() if isinstance(r[0], datetime) else str(r[0])[:10],
            risk_tier=str(r[1]),
            count=int(r[2]),
        )
        for r in trend_rows
    ]

    escalated_sq = (
        select(HumanReview.case_id)
        .distinct()
        .subquery()
    )
    rate_rows = (
        await session.execute(
            select(
                RiskAssessment.risk_tier,
                func.count(func.distinct(RiskAssessment.case_id)),
                func.count(func.distinct(escalated_sq.c.case_id)),
            )
            .outerjoin(escalated_sq, escalated_sq.c.case_id == RiskAssessment.case_id)
            .group_by(RiskAssessment.risk_tier)
            .order_by(RiskAssessment.risk_tier.asc())
        )
    ).all()
    human_rates = [
        RiskHumanReviewRate(
            risk_tier=str(r[0]),
            total_cases=int(r[1]),
            escalated_cases=int(r[2]),
            human_review_rate=round(int(r[2]) / int(r[1]), 4) if int(r[1]) > 0 else 0.0,
        )
        for r in rate_rows
    ]

    return RiskAnalyticsResponse(
        low_count=tier_counts.get("low", 0),
        medium_count=tier_counts.get("medium", 0),
        high_count=tier_counts.get("high", 0),
        critical_count=tier_counts.get("critical", 0),
        distribution_over_time=distribution_over_time,
        human_review_rate_by_risk=human_rates,
    )


async def get_investigation_analytics(session: AsyncSession) -> InvestigationAnalyticsResponse:
    """Compute LangGraph execution telemetry statistics."""
    status_rows = (
        await session.execute(
            select(AgentRun.status, func.count(AgentRun.id)).group_by(AgentRun.status)
        )
    ).all()
    status_dist = {str(r[0]): int(r[1]) for r in status_rows}
    total = sum(status_dist.values())
    completed = status_dist.get("completed", 0)
    failed = status_dist.get("failed", 0)
    interrupted = status_dist.get("interrupted", 0)

    avg_dur = await session.scalar(
        select(
            func.avg(func.extract("epoch", AgentRun.completed_at - AgentRun.started_at))
        ).where(AgentRun.completed_at.is_not(None))
    )
    err_count = int(
        (
            await session.scalar(
                select(func.count(AgentRun.id)).where(AgentRun.error_message.is_not(None))
            )
        )
        or 0
    )

    finished = completed + failed
    success_rate = round(completed / finished, 4) if finished > 0 else 0.0

    return InvestigationAnalyticsResponse(
        total_runs=total,
        completed_runs=completed,
        failed_runs=failed,
        interrupted_runs=interrupted,
        success_rate=success_rate,
        avg_duration_seconds=round(float(avg_dur), 4) if avg_dur is not None else None,
        status_distribution=status_dist,
        recorded_error_count=err_count,
    )


async def get_review_analytics(
    session: AsyncSession,
    *,
    include_workload: bool,
) -> ReviewAnalyticsResponse:
    """Compute human review queue and decision statistics."""
    pending_count = int(
        (
            await session.scalar(
                select(func.count(HumanReview.id)).where(
                    HumanReview.status.in_(ACTIVE_REVIEW_STATUSES)
                )
            )
        )
        or 0
    )
    completed_count = int(
        (
            await session.scalar(
                select(func.count(HumanReview.id)).where(
                    HumanReview.status.in_(TERMINAL_REVIEW_STATUSES)
                )
            )
        )
        or 0
    )
    approved_count = int(
        (
            await session.scalar(
                select(func.count(HumanReview.id)).where(
                    HumanReview.status.in_(("approved", "approved_modified"))
                )
            )
        )
        or 0
    )
    rejected_count = int(
        (
            await session.scalar(
                select(func.count(HumanReview.id)).where(HumanReview.status == "rejected")
            )
        )
        or 0
    )
    escalated_count = int(
        (
            await session.scalar(
                select(func.count(HumanReview.id)).where(HumanReview.status == "escalated")
            )
        )
        or 0
    )

    avg_dur = await session.scalar(
        select(
            func.avg(func.extract("epoch", HumanReview.decided_at - HumanReview.created_at))
        ).where(HumanReview.decided_at.is_not(None))
    )

    workload: list[ReviewerWorkloadItem] = []
    if include_workload:
        w_rows = (
            await session.execute(
                select(HumanReview.decided_by, func.count(HumanReview.id))
                .where(HumanReview.decided_by.is_not(None))
                .group_by(HumanReview.decided_by)
                .order_by(func.count(HumanReview.id).desc())
            )
        ).all()
        workload = [
            ReviewerWorkloadItem(reviewer_id=str(r[0]), decided_count=int(r[1]))
            for r in w_rows
        ]

    return ReviewAnalyticsResponse(
        pending_reviews=pending_count,
        completed_reviews=completed_count,
        avg_review_duration_seconds=round(float(avg_dur), 4) if avg_dur is not None else None,
        approved_count=approved_count,
        rejected_count=rejected_count,
        escalated_count=escalated_count,
        reviewer_workload=workload,
    )
