"""PostgreSQL-backed durable workflow job queue model."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class WorkflowJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Durable job queue entry for starting or resuming LangGraph workflows."""

    __tablename__ = "workflow_jobs"
    __table_args__ = (
        CheckConstraint(
            "job_type IN ('START_CASE', 'RESUME_CASE')",
            name="ck_workflow_jobs_valid_type",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="ck_workflow_jobs_valid_status",
        ),
        CheckConstraint("attempt_count >= 0", name="ck_workflow_jobs_non_negative_attempts"),
        Index("ix_workflow_jobs_claim", "status", "run_after"),
    )

    case_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("refund_cases.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_type: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    run_after: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
