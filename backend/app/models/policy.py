"""Refund policy document model supporting PostgreSQL FTS and pgvector."""

from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, Computed, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class PolicyDocument(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Company refund policy document searchable via FTS and optional pgvector."""

    __tablename__ = "policy_documents"
    __table_args__ = (
        Index("ix_policy_documents_search_tsv", "search_tsv", postgresql_using="gin"),
    )

    slug: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    search_tsv: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed(
            "to_tsvector('english', coalesce(title, '') || ' ' || "
            "coalesce(category, '') || ' ' || coalesce(content, ''))",
            persisted=True,
        ),
        nullable=False,
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(1536), nullable=True)
    policy_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
