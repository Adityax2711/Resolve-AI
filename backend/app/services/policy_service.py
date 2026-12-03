"""Policy lookup service using honest PostgreSQL Full-Text Search."""

from sqlalchemy import case, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.policy import PolicyDocument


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

    # Fallback when query words yield zero websearch hits but a category filter was provided.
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
