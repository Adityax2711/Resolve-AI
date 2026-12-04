"""Read-only append-only audit log query endpoints with PII/secret redaction."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select

from app.api.deps import DbSession, require_permission
from app.core.permissions import Permission
from app.models.audit_log import AuditLog
from app.models.user import User
from app.observability.redaction import redact_payload
from app.schemas.audit import AuditLogEntryDTO, AuditLogListResponse

router = APIRouter(prefix="/audit-logs", tags=["audit"])


async def _load_actor_roles(session: DbSession, entries: list[AuditLog]) -> dict[str, str]:
    user_uuids: set[uuid.UUID] = set()
    for entry in entries:
        if entry.actor_type == "human":
            try:
                user_uuids.add(uuid.UUID(entry.actor_id))
            except ValueError:
                continue
    if not user_uuids:
        return {}
    rows = (
        await session.execute(select(User.id, User.role).where(User.id.in_(user_uuids)))
    ).all()
    return {str(uid): str(role) for uid, role in rows}


def _to_dto(entry: AuditLog, role_map: dict[str, str]) -> AuditLogEntryDTO:
    return AuditLogEntryDTO(
        seq_id=entry.seq_id,
        event_id=entry.event_id,
        case_id=entry.case_id,
        actor_type=entry.actor_type,
        actor_id=entry.actor_id,
        actor_role=role_map.get(entry.actor_id),
        action=entry.action,
        resource_type=entry.resource_type,
        resource_id=entry.resource_id,
        details=redact_payload(dict(entry.details or {})),
        prev_hash=entry.prev_hash,
        entry_hash=entry.entry_hash,
        created_at=entry.created_at,
    )


@router.get("", response_model=AuditLogListResponse)
async def list_audit_logs(
    _user: Annotated[User, Depends(require_permission(Permission.AUDIT_READ))],
    session: DbSession,
    case_id: Annotated[uuid.UUID | None, Query()] = None,
    actor_id: Annotated[str | None, Query(max_length=128)] = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
    resource_type: Annotated[str | None, Query(max_length=64)] = None,
    created_from: Annotated[datetime | None, Query()] = None,
    created_to: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditLogListResponse:
    """Query immutable audit log entries with pagination, filtering, and redaction."""
    stmt = select(AuditLog)
    if case_id is not None:
        stmt = stmt.where(AuditLog.case_id == case_id)
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if resource_type:
        stmt = stmt.where(AuditLog.resource_type == resource_type)
    if created_from is not None:
        stmt = stmt.where(AuditLog.created_at >= created_from)
    if created_to is not None:
        stmt = stmt.where(AuditLog.created_at <= created_to)

    total = int((await session.scalar(select(func.count()).select_from(stmt.subquery()))) or 0)
    rows = list(
        (
            await session.execute(
                stmt.order_by(AuditLog.seq_id.desc()).limit(limit).offset(offset)
            )
        )
        .scalars()
        .all()
    )
    role_map = await _load_actor_roles(session, rows)
    return AuditLogListResponse(
        items=[_to_dto(r, role_map) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{audit_id}", response_model=AuditLogEntryDTO)
async def get_audit_log_entry(
    audit_id: uuid.UUID,
    _user: Annotated[User, Depends(require_permission(Permission.AUDIT_READ))],
    session: DbSession,
) -> AuditLogEntryDTO:
    """Retrieve a single audit event by event_id."""
    entry = await session.scalar(select(AuditLog).where(AuditLog.event_id == audit_id))
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audit entry not found")
    role_map = await _load_actor_roles(session, [entry])
    return _to_dto(entry, role_map)
