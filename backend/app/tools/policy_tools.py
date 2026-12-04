"""Controlled refund policy retrieval tool."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.tools import (
    PolicyPassageDTO,
    SearchRefundPolicyInput,
    SearchRefundPolicyOutput,
)
from app.services.policy_service import search_policies_hybrid


async def search_refund_policy(
    session: AsyncSession,
    params: SearchRefundPolicyInput,
) -> SearchRefundPolicyOutput:
    """Search active refund policies and return relevant passages with references."""
    retrieval_mode, matches = await search_policies_hybrid(
        session,
        query=params.query,
        category=params.category,
        top_k=params.top_k,
    )
    return SearchRefundPolicyOutput(
        retrieval_mode=retrieval_mode,
        matches=[
            PolicyPassageDTO(
                id=policy.id,
                slug=policy.slug,
                title=policy.title,
                category=policy.category,
                version=policy.version,
                passage=passage,
                score=score,
                metadata=dict(policy.policy_metadata or {}),
            )
            for policy, score, passage in matches
        ],
    )
