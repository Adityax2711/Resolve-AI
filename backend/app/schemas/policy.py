"""Refund policy schemas."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class PolicyResponse(BaseModel):
    """Policy document representation."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    slug: str
    title: str
    category: str
    version: str
    content: str
    policy_metadata: dict[str, Any] = Field(serialization_alias="metadata")
    is_active: bool
    created_at: datetime


class PolicySearchResult(BaseModel):
    """Ranked policy search result with relevant passage."""

    policy: PolicyResponse
    score: float
    passage: str | None = None


class PolicySearchResponse(BaseModel):
    """Response for policy retrieval endpoint."""

    retrieval_mode: str
    query: str
    results: list[PolicySearchResult]
