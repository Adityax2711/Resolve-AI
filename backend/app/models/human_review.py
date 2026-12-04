"""Human-in-the-loop review queue and decision model."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class HumanReview(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Escalated case review item requiring operator authorization."""

    __tablename__ = "human_reviews"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'in_review', 'more_info_requested', 'escalated', "
            "'approved', 'approved_modified', 'rejected')",
            name="ck_human_reviews_valid_status",
        ),
        CheckConstraint(
            "final_approved_amount_cents IS NULL OR final_approved_amount_cents >= 0",
            name="ck_human_reviews_non_negative_final_amount",
        ),
        CheckConstraint("version >= 1", name="ck_human_reviews_positive_version"),
        Index(
            "uq_human_reviews_pending_case",
            "case_id",
            unique=True,
            postgresql_where=text(
                "status IN ('pending', 'in_review', 'more_info_requested', 'escalated')"
            ),
        ),
    )

    case_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("refund_cases.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)
    escalation_reason: Mapped[str] = mapped_column(Text, nullable=False)
    escalated_to_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ai_recommended_action: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ai_recommended_amount_cents: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    final_approved_amount_cents: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    operator_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    authorization_token: Mapped[str | None] = mapped_column(
        String(128),
        unique=True,
        nullable=True,
    )
    authorization_consumed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
