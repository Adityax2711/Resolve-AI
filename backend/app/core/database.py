"""Async SQLAlchemy engine and session management."""

from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings


def create_engine_and_sessionmaker(
    database_url: str | None = None,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Create an async SQLAlchemy engine and configured session factory."""
    settings = get_settings()
    url = database_url or settings.database_url
    engine = create_async_engine(
        url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout,
        pool_recycle=settings.db_pool_recycle,
        pool_pre_ping=True,
    )
    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    return engine, session_factory


engine, AsyncSessionLocal = create_engine_and_sessionmaker()


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding an async database session."""
    async with AsyncSessionLocal() as session:
        yield session


async def check_database_readiness(session: AsyncSession) -> tuple[bool, str]:
    """Verify PostgreSQL connectivity and that the pgvector extension is installed."""
    try:
        result = await session.execute(
            text(
                "SELECT 1 AS alive, "
                "EXISTS(SELECT 1 FROM pg_extension WHERE extname = 'vector') AS has_vector"
            )
        )
        row = result.one()
        if row.alive != 1:
            return False, "unexpected database ping result"
        if not row.has_vector:
            return False, "pgvector extension is not installed"
        return True, "ok"
    except Exception as exc:
        return False, f"database check failed: {exc.__class__.__name__}"
