"""Phase 3 Stage 2 migration: complete human review lifecycle and review_events.

Revision ID: 0004_phase3_reviews_lifecycle
Revises: 0003_phase3_auth_and_rbac
Create Date: 2026-12-04 16:25:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004_phase3_reviews_lifecycle"
down_revision: str | Sequence[str] | None = "0003_phase3_auth_and_rbac"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Backward-compatibly extend human_reviews and refund_cases, and add review_events."""
    # Extend refund_cases
    op.add_column(
        "refund_cases",
        sa.Column(
            "assigned_to",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_refund_cases_assigned_to", "refund_cases", ["assigned_to"])
    op.drop_constraint("ck_refund_cases_valid_status", "refund_cases", type_="check")
    op.create_check_constraint(
        "ck_refund_cases_valid_status",
        "refund_cases",
        "status IN ('NEW', 'INVESTIGATING', 'PENDING_HUMAN', 'MORE_INFO_REQUIRED', "
        "'AUTO_RESOLVED', 'HUMAN_RESOLVED', 'REJECTED', 'FAILED_ESCALATED')",
    )

    # Extend human_reviews
    op.add_column("human_reviews", sa.Column("escalated_to_role", sa.String(32), nullable=True))
    op.add_column("human_reviews", sa.Column("decision_reason", sa.Text(), nullable=True))
    op.add_column(
        "human_reviews",
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
    )
    op.add_column(
        "human_reviews",
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "human_reviews",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_human_reviews_assigned_to", "human_reviews", ["assigned_to"])

    op.drop_index("uq_human_reviews_pending_case", table_name="human_reviews")
    op.drop_constraint("ck_human_reviews_valid_status", "human_reviews", type_="check")
    op.create_check_constraint(
        "ck_human_reviews_valid_status",
        "human_reviews",
        "status IN ('pending', 'in_review', 'more_info_requested', 'escalated', "
        "'approved', 'approved_modified', 'rejected')",
    )
    op.create_check_constraint(
        "ck_human_reviews_positive_version",
        "human_reviews",
        "version >= 1",
    )
    op.create_index(
        "uq_human_reviews_pending_case",
        "human_reviews",
        ["case_id"],
        unique=True,
        postgresql_where=sa.text(
            "status IN ('pending', 'in_review', 'more_info_requested', 'escalated')"
        ),
    )

    # Create review_events table
    op.create_table(
        "review_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "review_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("human_reviews.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("refund_cases.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "actor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("action", sa.String(48), nullable=False),
        sa.Column("previous_status", sa.String(24), nullable=False),
        sa.Column("new_status", sa.String(24), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_review_events_review_id", "review_events", ["review_id"])
    op.create_index("ix_review_events_case_id", "review_events", ["case_id"])


def downgrade() -> None:
    """Revert Phase 3 review lifecycle schema extensions."""
    op.drop_index("ix_review_events_case_id", table_name="review_events")
    op.drop_index("ix_review_events_review_id", table_name="review_events")
    op.drop_table("review_events")

    op.drop_index("uq_human_reviews_pending_case", table_name="human_reviews")
    op.drop_constraint("ck_human_reviews_positive_version", "human_reviews", type_="check")
    op.drop_constraint("ck_human_reviews_valid_status", "human_reviews", type_="check")
    op.create_check_constraint(
        "ck_human_reviews_valid_status",
        "human_reviews",
        "status IN ('pending', 'approved', 'approved_modified', 'rejected')",
    )
    op.create_index(
        "uq_human_reviews_pending_case",
        "human_reviews",
        ["case_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.drop_index("ix_human_reviews_assigned_to", table_name="human_reviews")
    op.drop_column("human_reviews", "updated_at")
    op.drop_column("human_reviews", "assigned_at")
    op.drop_column("human_reviews", "version")
    op.drop_column("human_reviews", "decision_reason")
    op.drop_column("human_reviews", "escalated_to_role")

    op.drop_constraint("ck_refund_cases_valid_status", "refund_cases", type_="check")
    op.create_check_constraint(
        "ck_refund_cases_valid_status",
        "refund_cases",
        "status IN ('NEW', 'INVESTIGATING', 'PENDING_HUMAN', 'AUTO_RESOLVED', "
        "'HUMAN_RESOLVED', 'REJECTED', 'FAILED_ESCALATED')",
    )
    op.drop_index("ix_refund_cases_assigned_to", table_name="refund_cases")
    op.drop_column("refund_cases", "assigned_to")
