"""Phase 2 incremental schema extensions for idempotent refund investigation requests.

Revision ID: 0002_phase2_agent_extensions
Revises: 0001_initial_schema
Create Date: 2026-12-03 21:47:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002_phase2_agent_extensions"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add unique idempotency_key column to refund_cases."""
    op.add_column(
        "refund_cases",
        sa.Column("idempotency_key", sa.String(128), nullable=True),
    )
    op.create_unique_constraint(
        "uq_refund_cases_idempotency_key",
        "refund_cases",
        ["idempotency_key"],
    )


def downgrade() -> None:
    """Remove idempotency_key column from refund_cases."""
    op.drop_constraint("uq_refund_cases_idempotency_key", "refund_cases", type_="unique")
    op.drop_column("refund_cases", "idempotency_key")
