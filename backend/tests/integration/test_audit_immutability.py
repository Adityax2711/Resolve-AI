"""Integration tests for append-only audit_logs immutability and hash-chain verification."""

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuditIntegrityError
from app.models.audit_log import AuditLog
from app.services.audit_service import append_audit_log, verify_audit_chain


async def test_audit_log_hash_chain_grows_and_verifies(db_session: AsyncSession) -> None:
    """Appending multiple audit events produces a valid, unbroken SHA-256 chain."""
    first = await append_audit_log(
        db_session,
        actor_type="system",
        actor_id="test_runner",
        action="TEST_EVENT_1",
        resource_type="test",
        resource_id="res-1",
        details={"step": 1},
    )
    second = await append_audit_log(
        db_session,
        actor_type="agent",
        actor_id="phase1_check",
        action="TEST_EVENT_2",
        resource_type="test",
        resource_id="res-2",
        details={"step": 2},
    )
    await db_session.commit()

    assert second.prev_hash == first.entry_hash
    is_valid, count = await verify_audit_chain(db_session)
    assert is_valid is True
    assert count >= 2


async def test_audit_log_rejects_update_and_delete(db_session: AsyncSession) -> None:
    """PostgreSQL trigger must reject UPDATE and DELETE on audit_logs."""
    entry = await append_audit_log(
        db_session,
        actor_type="system",
        actor_id="immutability_test",
        action="IMMUTABLE_CHECK",
        resource_type="audit",
        resource_id="check-1",
        details={"ok": True},
    )
    await db_session.commit()
    entry_seq_id = entry.seq_id

    with pytest.raises(DBAPIError, match="append-only"):
        await db_session.execute(
            update(AuditLog)
            .where(AuditLog.seq_id == entry_seq_id)
            .values(action="TAMPERED")
        )
    await db_session.rollback()

    with pytest.raises(DBAPIError, match="append-only"):
        await db_session.execute(delete(AuditLog).where(AuditLog.seq_id == entry_seq_id))
    await db_session.rollback()


async def test_verify_audit_chain_detects_tampering_if_trigger_bypassed(
    db_session: AsyncSession,
) -> None:
    """Confirm verify_audit_chain detects payload tampering even if trigger were disabled."""
    entry = await append_audit_log(
        db_session,
        actor_type="system",
        actor_id="tamper_sim",
        action="TAMPER_TARGET",
        resource_type="audit",
        resource_id="target-1",
        details={"amount_cents": 1500},
    )
    await db_session.commit()

    # Temporarily disable trigger inside test DB, tamper row, verify detection, then restore.
    await db_session.execute(
        text("ALTER TABLE audit_logs DISABLE TRIGGER trg_audit_logs_append_only;")
    )
    await db_session.execute(
        update(AuditLog)
        .where(AuditLog.seq_id == entry.seq_id)
        .values(details={"amount_cents": 999999})
    )
    await db_session.execute(
        text("ALTER TABLE audit_logs ENABLE TRIGGER trg_audit_logs_append_only;")
    )
    await db_session.commit()

    with pytest.raises(AuditIntegrityError, match="Tampered entry_hash"):
        await verify_audit_chain(db_session)

    # Restore original details so subsequent tests see a valid chain.
    stored = await db_session.scalar(select(AuditLog).where(AuditLog.seq_id == entry.seq_id))
    assert stored is not None
    await db_session.execute(
        text("ALTER TABLE audit_logs DISABLE TRIGGER trg_audit_logs_append_only;")
    )
    await db_session.execute(
        update(AuditLog)
        .where(AuditLog.seq_id == entry.seq_id)
        .values(details={"amount_cents": 1500})
    )
    await db_session.execute(
        text("ALTER TABLE audit_logs ENABLE TRIGGER trg_audit_logs_append_only;")
    )
    await db_session.commit()

    is_valid, _ = await verify_audit_chain(db_session)
    assert is_valid is True
