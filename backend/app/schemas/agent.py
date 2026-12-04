"""Pydantic schemas for agent run telemetry endpoints."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AgentRunResponse(BaseModel):
    """Agent execution run details."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    case_id: uuid.UUID
    thread_id: str
    status: str
    step_count: int
    retry_count: int
    node_trace: list[dict[str, Any]]
    error_message: str | None = None
    started_at: datetime
    completed_at: datetime | None = None
