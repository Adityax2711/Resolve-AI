"""Synthetic refund ledger transaction model with strict idempotency."""

import uuid
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class RefundTransaction(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Idempotent synthetic refund ledger entry."""

    __tablename__ = "refund_transactions"
    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="ck_refund_transactions_positive_amount"),
        CheckConstraint(
            "authorization_source IN ('deterministic_gate', 'human_review')",
            name="ck_refund_transactions_valid_auth_source",
        ),
        CheckConstraint(
            "status IN ('completed', 'failed')",
            name="ck_refund_transactions_valid_status",
        ),
    )

    case_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("refund_cases.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    authorization_source: Mapped[str] = mapped_column(String(32), nullable=False)
    authorization_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="completed")
    ledger_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
