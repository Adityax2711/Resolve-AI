"""Shared health and readiness schemas."""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Liveness endpoint response."""

    status: Literal["ok"]
    service: str
    environment: str
    llm_provider: str
    retrieval_mode: str


class ReadinessResponse(BaseModel):
    """Readiness endpoint response reflecting backing dependencies."""

    status: Literal["ready", "not_ready"]
    checks: dict[str, str]
