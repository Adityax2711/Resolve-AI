"""Synthetic order model with strict minor-unit refund balance invariants."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class Order(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Synthetic customer order."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('delivered', 'in_transit', 'cancelled', 'refunded', 'partially_refunded')",
            name="ck_orders_valid_status",
        ),
        CheckConstraint("total_amount_cents > 0", name="ck_orders_positive_total"),
        CheckConstraint(
            "refunded_amount_cents >= 0 AND refunded_amount_cents <= total_amount_cents",
            name="ck_orders_refund_within_total",
        ),
    )

    order_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="delivered")
    total_amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    refunded_amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    ordered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    customer = relationship("Customer", back_populates="orders")
