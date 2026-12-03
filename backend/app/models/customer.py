"""Synthetic customer profile model."""

from sqlalchemy import BigInteger, CheckConstraint, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class Customer(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Synthetic e-commerce customer."""

    __tablename__ = "customers"
    __table_args__ = (
        CheckConstraint(
            "tier IN ('standard', 'vip', 'flagged')",
            name="ck_customers_valid_tier",
        ),
        CheckConstraint("account_age_days >= 0", name="ck_customers_non_negative_age"),
        CheckConstraint(
            "lifetime_orders_count >= 0",
            name="ck_customers_non_negative_orders",
        ),
        CheckConstraint(
            "lifetime_spend_cents >= 0",
            name="ck_customers_non_negative_spend",
        ),
    )

    external_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    tier: Mapped[str] = mapped_column(String(32), nullable=False, default="standard")
    account_age_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lifetime_orders_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lifetime_spend_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)

    orders = relationship("Order", back_populates="customer", lazy="selectin")
    cases = relationship("RefundCase", back_populates="customer", lazy="selectin")
