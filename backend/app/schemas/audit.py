"""Pydantic schemas for read-only audit log query endpoints."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class AuditLogEntryDTO(BaseModel):
    """Redacted audit log entry returned by read-only audit APIs."""

    seq_id: int
    event_id: uuid.UUID
    case_id: uuid.UUID | None = None
    actor_type: str
    actor_id: str
    actor_role: str | None = None
    action: str
    resource_type: str
    resource_id: str
    details: dict[str, Any]
    prev_hash: str
    entry_hash: str
    created_at: datetime


class AuditLogListResponse(BaseModel):
    """Paginated read-only audit log response."""

    items: list[AuditLogEntryDTO]
    total: int
    limit: int
    offset: int
