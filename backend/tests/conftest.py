"""Shared pytest fixtures for unit and Postgres/Redis integration tests."""

import asyncio
import os
import sys
from collections.abc import AsyncIterator

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import pytest_asyncio
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from alembic import command
from app.agent.checkpointer import open_postgres_checkpointer
from app.core.config import get_settings
from app.core.database import get_db_session
from app.core.redis import create_redis_client
from app.main import create_app
from app.seeds.seed_data import seed_database


def _get_test_db_url() -> str:
    return os.environ.get("TEST_DATABASE_URL", get_settings().test_database_url)


async def _ensure_test_database_exists(test_url: str) -> None:
    """Create the dedicated test database if it does not already exist."""
    db_name = test_url.rsplit("/", 1)[-1]
    admin_url = test_url.rsplit("/", 1)[0] + "/postgres"
    admin_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with admin_engine.connect() as conn:
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": db_name},
            )
            if not exists:
                await conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    finally:
        await admin_engine.dispose()


def _reset_and_upgrade_migrations(test_url: str) -> None:
    """Run Alembic downgrade+upgrade in a dedicated worker thread."""
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", test_url)
    alembic_cfg.attributes["use_config_url"] = True

    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")


@pytest_asyncio.fixture(scope="session")
async def migrated_test_engine() -> AsyncIterator[AsyncEngine]:
    """Run Alembic migrations on the isolated test database once per session."""
    test_url = _get_test_db_url()
    await _ensure_test_database_exists(test_url)
    await asyncio.to_thread(_reset_and_upgrade_migrations, test_url)

    engine = create_async_engine(test_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        await seed_database(session)

    async with open_postgres_checkpointer(test_url, setup_tables=True):
        pass

    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def db_session(migrated_test_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Provide an async session for each integration test."""
    session_factory = async_sessionmaker(
        migrated_test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def client(migrated_test_engine: AsyncEngine) -> AsyncIterator[AsyncClient]:
    """Provide an HTTPX AsyncClient wired to the test database and Redis."""
    app = create_app()
    session_factory = async_sessionmaker(
        migrated_test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = _override_db
    redis_client = create_redis_client()
    keys = await redis_client.keys("rl:*")
    if keys:
        await redis_client.delete(*keys)
    app.state.redis = redis_client
    app.state.db_session_factory = session_factory
    app.state.database_url = _get_test_db_url()

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
            yield async_client
    finally:
        await app.state.redis.aclose()
        app.dependency_overrides.clear()
