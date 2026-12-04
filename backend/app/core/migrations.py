"""Idempotent advisory-locked Alembic migration runner for serverless startup."""

from pathlib import Path

from alembic.config import Config
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncEngine

from alembic import command


async def ensure_migrations_applied(engine: AsyncEngine) -> None:
    """Run Alembic upgrade head under an advisory lock when AUTO_RUN_MIGRATIONS is true."""
    alembic_ini = Path(__file__).resolve().parents[2] / "alembic.ini"
    alembic_cfg = Config(str(alembic_ini))
    alembic_cfg.set_main_option("script_location", str(alembic_ini.parent / "alembic"))

    def _upgrade(sync_conn: Connection) -> None:
        alembic_cfg.attributes["connection"] = sync_conn
        command.upgrade(alembic_cfg, "head")

    async with engine.begin() as conn:
        await conn.execute(text("SELECT pg_advisory_xact_lock(904512341)"))
        await conn.run_sync(_upgrade)
