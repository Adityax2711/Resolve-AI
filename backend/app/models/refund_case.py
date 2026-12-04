"""Refund case model representing customer refund requests."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class RefundCase(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Customer refund investigation and resolution case."""

    __tablename__ = "refund_cases"
    __table_args__ = (
        CheckConstraint(
            "status IN ('NEW', 'INVESTIGATING', 'PENDING_HUMAN', 'MORE_INFO_REQUIRED', "
            "'AUTO_RESOLVED', 'HUMAN_RESOLVED', 'REJECTED', 'FAILED_ESCALATED')",
            name="ck_refund_cases_valid_status",
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'critical')",
            name="ck_refund_cases_valid_priority",
        ),
        CheckConstraint(
            "requested_amount_cents IS NULL OR requested_amount_cents > 0",
            name="ck_refund_cases_positive_requested_amount",
        ),
        CheckConstraint(
            "approved_amount_cents IS NULL OR approved_amount_cents >= 0",
            name="ck_refund_cases_non_negative_approved_amount",
        ),
    )

    case_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    submitted_order_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    customer_email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    reason_text: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    requested_amount_cents: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    approved_amount_cents: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="NEW", index=True)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    langgraph_thread_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    is_simulation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    extracted_entities: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    ai_recommendation: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    customer = relationship("Customer", back_populates="cases")
    order = relationship("Order")
