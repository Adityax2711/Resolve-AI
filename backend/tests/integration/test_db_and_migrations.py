"""Integration tests for PostgreSQL connectivity, Alembic migrations, and schema invariants."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

EXPECTED_TABLES = {
    "users",
    "customers",
    "orders",
    "refund_cases",
    "workflow_jobs",
    "policy_documents",
    "agent_runs",
    "risk_assessments",
    "human_reviews",
    "refund_transactions",
    "customer_messages",
    "audit_logs",
    "alembic_version",
}


async def test_database_connectivity_and_pgvector_extension(db_session: AsyncSession) -> None:
    """Verify live async connection and pgvector extension availability."""
    row = (
        await db_session.execute(
            text(
                "SELECT 1 AS alive, "
                "EXISTS(SELECT 1 FROM pg_extension WHERE extname = 'vector') AS has_vector"
            )
        )
    ).one()
    assert row.alive == 1
    assert row.has_vector is True


async def test_all_plan_tables_and_indexes_created(migrated_test_engine: AsyncEngine) -> None:
    """Verify Alembic created all 12 domain tables and key safety indexes."""
    async with migrated_test_engine.connect() as conn:
        table_rows = (
            await conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public'"
                )
            )
        ).scalars().all()
        assert EXPECTED_TABLES.issubset(set(table_rows))

        index_rows = (
            await conn.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE schemaname = 'public'"
                )
            )
        ).scalars().all()
        assert "uq_human_reviews_pending_case" in index_rows
        assert "ix_policy_documents_search_tsv" in index_rows
        assert "ix_workflow_jobs_claim" in index_rows
