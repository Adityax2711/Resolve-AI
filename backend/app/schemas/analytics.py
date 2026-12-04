"""Pydantic schemas for ResolveAI analytics endpoints."""

from pydantic import BaseModel, Field


class CurrencyAmountBreakdown(BaseModel):
    """Monetary total strictly scoped to a single currency."""

    currency: str
    total_amount_cents: int
    transaction_count: int


class OverviewAnalyticsResponse(BaseModel):
    """High-level platform KPIs computed from PostgreSQL records."""

    total_cases: int
    approved_cases: int
    rejected_cases: int
    pending_human_reviews: int
    completed_investigations: int
    failed_investigations: int
    auto_authorized_count: int
    human_reviewed_count: int
    simulated_refund_totals_by_currency: list[CurrencyAmountBreakdown] = Field(default_factory=list)
    avg_investigation_duration_seconds: float | None = None


class RefundTrendPoint(BaseModel):
    """Daily refund transaction count and amount per currency."""

    date: str
    currency: str
    transaction_count: int
    total_amount_cents: int


class RefundAnalyticsResponse(BaseModel):
    """Refund transaction breakdown without mixing currencies."""

    counts_by_status: dict[str, int]
    amounts_by_currency: list[CurrencyAmountBreakdown]
    trends_over_time: list[RefundTrendPoint]
    successful_refunds: int
    failed_refund_attempts: int


class RiskTrendPoint(BaseModel):
    """Daily risk assessment counts by tier."""

    date: str
    risk_tier: str
    count: int


class RiskHumanReviewRate(BaseModel):
    """Human review rate per risk tier."""

    risk_tier: str
    total_cases: int
    escalated_cases: int
    human_review_rate: float


class RiskAnalyticsResponse(BaseModel):
    """Risk distribution and escalation rate analytics."""

    low_count: int
    medium_count: int
    high_count: int
    critical_count: int
    distribution_over_time: list[RiskTrendPoint]
    human_review_rate_by_risk: list[RiskHumanReviewRate]


class InvestigationAnalyticsResponse(BaseModel):
    """LangGraph workflow execution telemetry analytics."""

    total_runs: int
    completed_runs: int
    failed_runs: int
    interrupted_runs: int
    success_rate: float
    avg_duration_seconds: float | None = None
    status_distribution: dict[str, int]
    recorded_error_count: int


class ReviewerWorkloadItem(BaseModel):
    """Per-reviewer workload summary (restricted to reviewer+ roles)."""

    reviewer_id: str
    decided_count: int


class ReviewAnalyticsResponse(BaseModel):
    """Human-in-the-loop review analytics."""

    pending_reviews: int
    completed_reviews: int
    avg_review_duration_seconds: float | None = None
    approved_count: int
    rejected_count: int
    escalated_count: int
    reviewer_workload: list[ReviewerWorkloadItem] = Field(default_factory=list)
