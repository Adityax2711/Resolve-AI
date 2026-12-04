"""Policy lookup service using PostgreSQL FTS and optional pgvector semantic hybrid retrieval."""

import logging
import re

from sqlalchemy import case, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.policy import PolicyDocument

logger = logging.getLogger(__name__)


def extract_relevant_passage(content: str, query: str, *, max_chars: int = 280) -> str:
    """Extract the most relevant passage from policy content for the given query."""
    cleaned = content.strip()
    if len(cleaned) <= max_chars:
        return cleaned

    terms = [t.lower() for t in re.findall(r"[a-zA-Z0-9]{3,}", query)]
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    if not terms or not sentences:
        return cleaned[:max_chars].rstrip() + "..."

    best_idx = 0
    best_hits = -1
    for idx, sentence in enumerate(sentences):
        lowered = sentence.lower()
        hits = sum(1 for term in terms if term in lowered)
        if hits > best_hits:
            best_hits = hits
            best_idx = idx

    snippet = sentences[best_idx]
    if (
        best_idx + 1 < len(sentences)
        and len(snippet) + len(sentences[best_idx + 1]) + 1 <= max_chars
    ):
        snippet = f"{snippet} {sentences[best_idx + 1]}"
    if len(snippet) > max_chars:
        return snippet[:max_chars].rstrip() + "..."
    return snippet


async def list_policies(session: AsyncSession) -> list[PolicyDocument]:
    """Return all active refund policy documents ordered by category and title."""
    result = await session.execute(
        select(PolicyDocument)
        .where(PolicyDocument.is_active.is_(True))
        .order_by(PolicyDocument.category.asc(), PolicyDocument.title.asc())
    )
    return list(result.scalars().all())


async def search_policies_fts(
    session: AsyncSession,
    *,
    query: str,
    category: str | None = None,
    top_k: int = 3,
) -> list[tuple[PolicyDocument, float]]:
    """Retrieve matching active policies using PostgreSQL tsvector FTS + category boost."""
    cleaned_query = query.strip()
    if not cleaned_query and not category:
        policies = await list_policies(session)
        return [(policy, 1.0) for policy in policies[:top_k]]

    ts_query = func.websearch_to_tsquery("english", cleaned_query) if cleaned_query else None

    if ts_query is not None:
        rank_expr = func.ts_rank_cd(PolicyDocument.search_tsv, ts_query)
        category_boost = (
            case((PolicyDocument.category == category, literal(0.25)), else_=literal(0.0))
            if category
            else literal(0.0)
        )
        score_expr = (rank_expr + category_boost).label("score")

        stmt = select(PolicyDocument, score_expr).where(PolicyDocument.is_active.is_(True))
        if category:
            stmt = stmt.where(
                PolicyDocument.search_tsv.bool_op("@@")(ts_query)
                | (PolicyDocument.category == category)
            )
        else:
            stmt = stmt.where(PolicyDocument.search_tsv.bool_op("@@")(ts_query))

        stmt = stmt.order_by(score_expr.desc(), PolicyDocument.title.asc()).limit(top_k)
        rows = (await session.execute(stmt)).all()
        if rows:
            return [(row[0], float(row[1])) for row in rows]

    if category:
        stmt_cat = (
            select(PolicyDocument)
            .where(PolicyDocument.is_active.is_(True), PolicyDocument.category == category)
            .order_by(PolicyDocument.title.asc())
            .limit(top_k)
        )
        cat_rows = (await session.execute(stmt_cat)).scalars().all()
        return [(policy, 0.25) for policy in cat_rows]

    return []


async def search_policies_hybrid(
    session: AsyncSession,
    *,
    query: str,
    query_embedding: list[float] | None = None,
    category: str | None = None,
    top_k: int = 3,
) -> tuple[str, list[tuple[PolicyDocument, float, str]]]:
    """Search policies using pgvector semantic similarity when configured, else honest FTS fallback.

    Returns (actual_retrieval_mode, [(PolicyDocument, score, passage), ...]).
    """
    settings = get_settings()
    if (
        settings.retrieval_mode == "hybrid_pgvector_fts"
        and settings.embedding_provider != "none"
        and query_embedding is not None
    ):
        if len(query_embedding) != settings.embedding_dimensions:
            raise ValueError(
                f"Embedding dimension mismatch: expected {settings.embedding_dimensions}, "
                f"got {len(query_embedding)}."
            )
        distance_expr = PolicyDocument.embedding.cosine_distance(query_embedding)
        similarity_expr = (literal(1.0) - distance_expr).label("similarity")
        stmt = (
            select(PolicyDocument, similarity_expr)
            .where(
                PolicyDocument.is_active.is_(True),
                PolicyDocument.embedding.is_not(None),
            )
            .order_by(distance_expr.asc())
            .limit(top_k)
        )
        if category:
            stmt = stmt.where(PolicyDocument.category == category)
        rows = (await session.execute(stmt)).all()
        if rows:
            logger.info("Policy retrieval executed using hybrid_pgvector_fts")
            return (
                "hybrid_pgvector_fts",
                [
                    (row[0], float(row[1]), extract_relevant_passage(row[0].content, query))
                    for row in rows
                ],
            )

    logger.info("Policy retrieval executed using keyword-based postgres_fts fallback")
    fts_matches = await search_policies_fts(session, query=query, category=category, top_k=top_k)
    return (
        "postgres_fts",
        [
            (policy, score, extract_relevant_passage(policy.content, query))
            for policy, score in fts_matches
        ],
    )
