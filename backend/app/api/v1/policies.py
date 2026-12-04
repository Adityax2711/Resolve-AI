"""Refund policy inspection and search endpoints."""

from fastapi import APIRouter, Query

from app.api.deps import AnalystUser, DbSession
from app.schemas.policy import PolicyResponse, PolicySearchResponse, PolicySearchResult
from app.services.policy_service import list_policies, search_policies_hybrid

router = APIRouter(prefix="/policies", tags=["policies"])


@router.get("", response_model=list[PolicyResponse])
async def get_policies(
    _current_user: AnalystUser,
    session: DbSession,
) -> list[PolicyResponse]:
    """List all active refund policy documents."""
    policies = await list_policies(session)
    return [PolicyResponse.model_validate(p) for p in policies]


@router.get("/search", response_model=PolicySearchResponse)
async def search_policies(
    _current_user: AnalystUser,
    session: DbSession,
    q: str = Query(default="", max_length=200),
    category: str | None = Query(default=None, max_length=64),
    top_k: int = Query(default=3, ge=1, le=20),
) -> PolicySearchResponse:
    """Search active refund policies using configured retrieval mode."""
    actual_mode, matches = await search_policies_hybrid(
        session,
        query=q,
        category=category,
        top_k=top_k,
    )
    return PolicySearchResponse(
        retrieval_mode=actual_mode,
        query=q,
        results=[
            PolicySearchResult(
                policy=PolicyResponse.model_validate(policy),
                score=score,
                passage=passage,
            )
            for policy, score, passage in matches
        ],
    )
