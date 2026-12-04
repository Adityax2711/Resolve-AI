"""Agent execution telemetry endpoints."""

import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import AnalystUser, DbSession
from app.models.agent_run import AgentRun
from app.schemas.agent import AgentRunResponse

router = APIRouter(prefix="/agent", tags=["agent"])


@router.get("/runs/{run_id}", response_model=AgentRunResponse)
async def get_agent_run(
    run_id: uuid.UUID,
    _current_user: AnalystUser,
    session: DbSession,
) -> AgentRunResponse:
    """Retrieve agent execution telemetry and node trace for a run."""
    run = await session.scalar(select(AgentRun).where(AgentRun.id == run_id))
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent run not found")
    return AgentRunResponse.model_validate(run)
