"""Append-only hash-chained audit logging service."""

import hashlib
import json
import uuid
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuditIntegrityError
from app.models.audit_log import AuditLog

GENESIS_HASH = "0" * 64
AUDIT_CHAIN_ADVISORY_LOCK_KEY = 9042001


def compute_entry_hash(
    *,
    event_id: uuid.UUID,
    case_id: uuid.UUID | None,
    actor_type: str,
    actor_id: str,
    action: str,
    resource_type: str,
    resource_id: str,
    details: dict[str, Any],
    prev_hash: str,
) -> str:
    """Compute deterministic SHA-256 hash over canonical audit entry fields."""
    canonical_payload = json.dumps(
        {
            "event_id": str(event_id),
            "case_id": str(case_id) if case_id is not None else None,
            "actor_type": actor_type,
            "actor_id": actor_id,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "details": details,
            "prev_hash": prev_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()


async def append_audit_log(
    session: AsyncSession,
    *,
    actor_type: str,
    actor_id: str,
    action: str,
    resource_type: str,
    resource_id: str,
    case_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an immutable hash-chained audit entry inside the caller's transaction."""
    # Serialize tail reads across concurrent writers for strict chain continuity.
    await session.execute(
        text("SELECT pg_advisory_xact_lock(:lock_key)"),
        {"lock_key": AUDIT_CHAIN_ADVISORY_LOCK_KEY},
    )

    last_hash_result = await session.execute(
        select(AuditLog.entry_hash).order_by(AuditLog.seq_id.desc()).limit(1)
    )
    prev_hash = last_hash_result.scalar_one_or_none() or GENESIS_HASH

    event_id = uuid.uuid4()
    normalized_details = details or {}
    entry_hash = compute_entry_hash(
        event_id=event_id,
        case_id=case_id,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=normalized_details,
        prev_hash=prev_hash,
    )

    entry = AuditLog(
        event_id=event_id,
        case_id=case_id,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=normalized_details,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
    )
    session.add(entry)
    await session.flush()
    return entry


async def verify_audit_chain(session: AsyncSession) -> tuple[bool, int]:
    """Verify the entire audit_logs hash chain sequentially.

    Returns (True, checked_count) if valid, or raises AuditIntegrityError on mismatch.
    """
    result = await session.execute(select(AuditLog).order_by(AuditLog.seq_id.asc()))
    entries = result.scalars().all()

    expected_prev = GENESIS_HASH
    for entry in entries:
        if entry.prev_hash != expected_prev:
            raise AuditIntegrityError(
                f"Broken prev_hash at seq_id={entry.seq_id}: "
                f"expected {expected_prev}, got {entry.prev_hash}"
            )

        recomputed = compute_entry_hash(
            event_id=entry.event_id,
            case_id=entry.case_id,
            actor_type=entry.actor_type,
            actor_id=entry.actor_id,
            action=entry.action,
            resource_type=entry.resource_type,
            resource_id=entry.resource_id,
            details=entry.details,
            prev_hash=entry.prev_hash,
        )
        if entry.entry_hash != recomputed:
            raise AuditIntegrityError(
                f"Tampered entry_hash at seq_id={entry.seq_id}: "
                f"expected {recomputed}, got {entry.entry_hash}"
            )
        expected_prev = entry.entry_hash

    return True, len(entries)
