"""Initial ResolveAI Phase 1 database schema with pgvector and append-only audit trigger.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-02 21:07:00
"""

from collections.abc import Sequence

import pgvector.sqlalchemy
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create pgvector extension, domain tables, indexes, and audit immutability trigger."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector;")

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('admin', 'senior_reviewer', 'reviewer', 'analyst')",
            name="ck_users_valid_role",
        ),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "customers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("external_id", sa.String(64), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("tier", sa.String(32), nullable=False, server_default="standard"),
        sa.Column("account_age_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lifetime_orders_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lifetime_spend_cents", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "tier IN ('standard', 'vip', 'flagged')",
            name="ck_customers_valid_tier",
        ),
        sa.CheckConstraint("account_age_days >= 0", name="ck_customers_non_negative_age"),
        sa.CheckConstraint("lifetime_orders_count >= 0", name="ck_customers_non_negative_orders"),
        sa.CheckConstraint("lifetime_spend_cents >= 0", name="ck_customers_non_negative_spend"),
        sa.UniqueConstraint("external_id", name="uq_customers_external_id"),
        sa.UniqueConstraint("email", name="uq_customers_email"),
    )
    op.create_index("ix_customers_email", "customers", ["email"], unique=True)

    op.create_table(
        "orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("order_number", sa.String(64), nullable=False),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(32), nullable=False, server_default="delivered"),
        sa.Column("total_amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("refunded_amount_cents", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(8), nullable=False, server_default="USD"),
        sa.Column(
            "items",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("ordered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('delivered', 'in_transit', 'cancelled', 'refunded', 'partially_refunded')",
            name="ck_orders_valid_status",
        ),
        sa.CheckConstraint("total_amount_cents > 0", name="ck_orders_positive_total"),
        sa.CheckConstraint(
            "refunded_amount_cents >= 0 AND refunded_amount_cents <= total_amount_cents",
            name="ck_orders_refund_within_total",
        ),
        sa.UniqueConstraint("order_number", name="uq_orders_order_number"),
    )
    op.create_index("ix_orders_order_number", "orders", ["order_number"], unique=True)
    op.create_index("ix_orders_customer_id", "orders", ["customer_id"], unique=False)

    op.create_table(
        "refund_cases",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("case_number", sa.String(64), nullable=False),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("orders.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("submitted_order_ref", sa.String(128), nullable=True),
        sa.Column("customer_email", sa.String(255), nullable=False),
        sa.Column("reason_text", sa.Text(), nullable=False),
        sa.Column("category", sa.String(64), nullable=True),
        sa.Column("requested_amount_cents", sa.BigInteger(), nullable=True),
        sa.Column("approved_amount_cents", sa.BigInteger(), nullable=True),
        sa.Column("currency", sa.String(8), nullable=False, server_default="USD"),
        sa.Column("status", sa.String(32), nullable=False, server_default="NEW"),
        sa.Column("priority", sa.String(16), nullable=False, server_default="medium"),
        sa.Column("langgraph_thread_id", sa.String(128), nullable=False),
        sa.Column("is_simulation", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("extracted_entities", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("ai_recommendation", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('NEW', 'INVESTIGATING', 'PENDING_HUMAN', 'AUTO_RESOLVED', "
            "'HUMAN_RESOLVED', 'REJECTED', 'FAILED_ESCALATED')",
            name="ck_refund_cases_valid_status",
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'critical')",
            name="ck_refund_cases_valid_priority",
        ),
        sa.CheckConstraint(
            "requested_amount_cents IS NULL OR requested_amount_cents > 0",
            name="ck_refund_cases_positive_requested_amount",
        ),
        sa.CheckConstraint(
            "approved_amount_cents IS NULL OR approved_amount_cents >= 0",
            name="ck_refund_cases_non_negative_approved_amount",
        ),
        sa.UniqueConstraint("case_number", name="uq_refund_cases_case_number"),
        sa.UniqueConstraint("langgraph_thread_id", name="uq_refund_cases_thread_id"),
    )
    op.create_index("ix_refund_cases_case_number", "refund_cases", ["case_number"], unique=True)
    op.create_index("ix_refund_cases_customer_id", "refund_cases", ["customer_id"], unique=False)
    op.create_index("ix_refund_cases_order_id", "refund_cases", ["order_id"], unique=False)
    op.create_index(
        "ix_refund_cases_customer_email",
        "refund_cases",
        ["customer_email"],
        unique=False,
    )
    op.create_index("ix_refund_cases_status", "refund_cases", ["status"], unique=False)
    op.create_index(
        "ix_refund_cases_is_simulation",
        "refund_cases",
        ["is_simulation"],
        unique=False,
    )

    op.create_table(
        "workflow_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("refund_cases.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("job_type", sa.String(32), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("status", sa.String(24), nullable=False, server_default="queued"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_by", sa.String(128), nullable=True),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "run_after",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "job_type IN ('START_CASE', 'RESUME_CASE')",
            name="ck_workflow_jobs_valid_type",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="ck_workflow_jobs_valid_status",
        ),
        sa.CheckConstraint("attempt_count >= 0", name="ck_workflow_jobs_non_negative_attempts"),
    )
    op.create_index("ix_workflow_jobs_case_id", "workflow_jobs", ["case_id"], unique=False)
    op.create_index(
        "ix_workflow_jobs_claim",
        "workflow_jobs",
        ["status", "run_after"],
        unique=False,
    )

    op.create_table(
        "policy_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("slug", sa.String(128), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("version", sa.String(32), nullable=False, server_default="1.0"),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "search_tsv",
            postgresql.TSVECTOR(),
            sa.Computed(
                "to_tsvector('english', coalesce(title, '') || ' ' || "
                "coalesce(category, '') || ' ' || coalesce(content, ''))",
                persisted=True,
            ),
            nullable=False,
        ),
        sa.Column("embedding", pgvector.sqlalchemy.Vector(1536), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("slug", name="uq_policy_documents_slug"),
    )
    op.create_index("ix_policy_documents_slug", "policy_documents", ["slug"], unique=True)
    op.create_index("ix_policy_documents_category", "policy_documents", ["category"], unique=False)
    op.create_index(
        "ix_policy_documents_search_tsv",
        "policy_documents",
        ["search_tsv"],
        unique=False,
        postgresql_using="gin",
    )

    op.create_table(
        "agent_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("refund_cases.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("thread_id", sa.String(128), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="running"),
        sa.Column("step_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "node_trace",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('running', 'interrupted', 'completed', 'failed')",
            name="ck_agent_runs_valid_status",
        ),
        sa.CheckConstraint("step_count >= 0", name="ck_agent_runs_non_negative_steps"),
        sa.CheckConstraint("retry_count >= 0", name="ck_agent_runs_non_negative_retries"),
    )
    op.create_index("ix_agent_runs_case_id", "agent_runs", ["case_id"], unique=False)
    op.create_index("ix_agent_runs_thread_id", "agent_runs", ["thread_id"], unique=False)

    op.create_table(
        "risk_assessments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("refund_cases.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("risk_score", sa.Integer(), nullable=False),
        sa.Column("risk_tier", sa.String(16), nullable=False),
        sa.Column("fraud_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column(
            "risk_factors",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "gate_decision",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "risk_score >= 0 AND risk_score <= 100",
            name="ck_risk_assessments_score_bounds",
        ),
        sa.CheckConstraint(
            "risk_tier IN ('low', 'medium', 'high', 'critical')",
            name="ck_risk_assessments_valid_tier",
        ),
        sa.CheckConstraint(
            "fraud_score >= 0.0 AND fraud_score <= 1.0",
            name="ck_risk_assessments_fraud_bounds",
        ),
    )
    op.create_index("ix_risk_assessments_case_id", "risk_assessments", ["case_id"], unique=False)

    op.create_table(
        "human_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("refund_cases.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "assigned_to",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "decided_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("escalation_reason", sa.Text(), nullable=False),
        sa.Column("ai_recommended_action", sa.String(32), nullable=True),
        sa.Column("ai_recommended_amount_cents", sa.BigInteger(), nullable=True),
        sa.Column("final_approved_amount_cents", sa.BigInteger(), nullable=True),
        sa.Column("operator_notes", sa.Text(), nullable=True),
        sa.Column("authorization_token", sa.String(128), nullable=True),
        sa.Column(
            "authorization_consumed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'approved_modified', 'rejected')",
            name="ck_human_reviews_valid_status",
        ),
        sa.CheckConstraint(
            "final_approved_amount_cents IS NULL OR final_approved_amount_cents >= 0",
            name="ck_human_reviews_non_negative_final_amount",
        ),
        sa.UniqueConstraint("authorization_token", name="uq_human_reviews_auth_token"),
    )
    op.create_index("ix_human_reviews_case_id", "human_reviews", ["case_id"], unique=False)
    op.create_index("ix_human_reviews_status", "human_reviews", ["status"], unique=False)
    op.create_index(
        "uq_human_reviews_pending_case",
        "human_reviews",
        ["case_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )

    op.create_table(
        "refund_transactions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("refund_cases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("orders.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False, server_default="USD"),
        sa.Column("authorization_source", sa.String(32), nullable=False),
        sa.Column("authorization_ref", sa.String(128), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="completed"),
        sa.Column(
            "ledger_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("amount_cents > 0", name="ck_refund_transactions_positive_amount"),
        sa.CheckConstraint(
            "authorization_source IN ('deterministic_gate', 'human_review')",
            name="ck_refund_transactions_valid_auth_source",
        ),
        sa.CheckConstraint(
            "status IN ('completed', 'failed')",
            name="ck_refund_transactions_valid_status",
        ),
        sa.UniqueConstraint("idempotency_key", name="uq_refund_transactions_idempotency_key"),
    )
    op.create_index(
        "ix_refund_transactions_case_id", "refund_transactions", ["case_id"], unique=False
    )
    op.create_index(
        "ix_refund_transactions_order_id", "refund_transactions", ["order_id"], unique=False
    )

    op.create_table(
        "customer_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("refund_cases.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("template_name", sa.String(64), nullable=False),
        sa.Column("recipient_email", sa.String(255), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "delivery_status",
            sa.String(24),
            nullable=False,
            server_default="sent_synthetic",
        ),
        sa.Column(
            "sent_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "delivery_status IN ('sent_synthetic', 'failed')",
            name="ck_customer_messages_valid_status",
        ),
        sa.UniqueConstraint("idempotency_key", name="uq_customer_messages_idempotency_key"),
    )
    op.create_index("ix_customer_messages_case_id", "customer_messages", ["case_id"], unique=False)

    op.create_table(
        "audit_logs",
        sa.Column("seq_id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("refund_cases.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("actor_type", sa.String(24), nullable=False),
        sa.Column("actor_id", sa.String(128), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("resource_type", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(128), nullable=False),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("prev_hash", sa.String(64), nullable=False),
        sa.Column("entry_hash", sa.String(64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "actor_type IN ('system', 'agent', 'human', 'customer')",
            name="ck_audit_logs_valid_actor_type",
        ),
        sa.UniqueConstraint("event_id", name="uq_audit_logs_event_id"),
    )
    op.create_index("ix_audit_logs_case_id", "audit_logs", ["case_id"], unique=False)
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"], unique=False)
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"], unique=False)

    # Enforce append-only immutability on audit_logs at the database layer.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only: % operations are prohibited', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_logs_append_only
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW
        EXECUTE FUNCTION prevent_audit_log_mutation();
        """
    )


def downgrade() -> None:
    """Drop triggers, functions, and tables in reverse dependency order."""
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_append_only ON audit_logs;")
    op.execute("DROP FUNCTION IF EXISTS prevent_audit_log_mutation();")

    op.drop_table("audit_logs")
    op.drop_table("customer_messages")
    op.drop_table("refund_transactions")
    op.drop_table("human_reviews")
    op.drop_table("risk_assessments")
    op.drop_table("agent_runs")
    op.drop_table("policy_documents")
    op.drop_table("workflow_jobs")
    op.drop_table("refund_cases")
    op.drop_table("orders")
    op.drop_table("customers")
    op.drop_table("users")
