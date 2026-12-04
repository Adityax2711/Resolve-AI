"""PostgreSQL-backed LangGraph AsyncPostgresSaver checkpoint management."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.core.config import get_settings


def to_psycopg_conn_string(database_url: str | None = None) -> str:
    """Convert SQLAlchemy asyncpg URL to standard postgresql:// URI for psycopg."""
    url = database_url or get_settings().database_url
    if url.startswith("postgresql+asyncpg://"):
        return url.replace("postgresql+asyncpg://", "postgresql://", 1)
    if url.startswith("postgresql+psycopg://"):
        return url.replace("postgresql+psycopg://", "postgresql://", 1)
    return url


@asynccontextmanager
async def open_postgres_checkpointer(
    database_url: str | None = None,
    *,
    setup_tables: bool = False,
) -> AsyncIterator[AsyncPostgresSaver]:
    """Open an AsyncPostgresSaver backed by PostgreSQL for durable workflow checkpoints."""
    conn_string = to_psycopg_conn_string(database_url)
    async with AsyncPostgresSaver.from_conn_string(conn_string) as checkpointer:
        if setup_tables:
            await checkpointer.setup()
        yield checkpointer
