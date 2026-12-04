"""ResolveAI FastAPI application entrypoint."""

import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agent.checkpointer import open_postgres_checkpointer
from app.api.deps import DbSession, get_redis
from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.database import (
    AsyncSessionLocal,
    check_database_readiness,
    engine,
)
from app.core.redis import check_redis_readiness, create_redis_client
from app.middleware.request_context import RequestContextMiddleware
from app.observability.langfuse import get_langfuse_tracker
from app.observability.metrics import render_prometheus_metrics
from app.observability.tracing import configure_tracing
from app.schemas.common import HealthResponse, ReadinessResponse
from app.seeds.seed_data import seed_database


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage Redis client, optional startup seeding, and clean resource shutdown."""
    settings = get_settings()
    app.state.redis = create_redis_client()
    app.state.db_session_factory = AsyncSessionLocal
    app.state.database_url = settings.database_url

    if settings.seed_on_startup:
        async with AsyncSessionLocal() as session:
            await seed_database(session)
        async with open_postgres_checkpointer(settings.database_url, setup_tables=True):
            pass

    try:
        yield
    finally:
        get_langfuse_tracker().flush()
        await app.state.redis.aclose()
        await engine.dispose()


def create_app() -> FastAPI:
    """Create and configure the ResolveAI FastAPI application."""
    settings = get_settings()

    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "Autonomous customer refund resolution platform with human-in-the-loop controls"
        ),
        lifespan=lifespan,
    )

    application.add_middleware(RequestContextMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    configure_tracing(application, engine=engine, settings=settings)

    @application.get("/metrics", include_in_schema=False)
    async def prometheus_metrics() -> Response:
        """Expose Prometheus metrics for scraping."""
        if not get_settings().metrics_enabled:
            return Response(status_code=status.HTTP_404_NOT_FOUND)
        payload, content_type = render_prometheus_metrics()
        return Response(content=payload, media_type=content_type)

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    async def health() -> HealthResponse:
        """Liveness probe verifying process responsiveness."""
        cfg = get_settings()
        return HealthResponse(
            status="ok",
            service=cfg.app_name,
            environment=cfg.app_env,
            llm_provider=cfg.llm_provider,
            retrieval_mode=cfg.retrieval_mode,
        )

    @application.get("/ready", response_model=ReadinessResponse, tags=["system"])
    async def ready(request: Request, session: DbSession) -> JSONResponse:
        """Readiness probe verifying PostgreSQL + pgvector and Redis connectivity."""
        redis_client = get_redis(request)
        db_ok, db_detail = await check_database_readiness(session)
        redis_ok, redis_detail = await check_redis_readiness(redis_client)

        all_ready = db_ok and redis_ok
        payload = ReadinessResponse(
            status="ready" if all_ready else "not_ready",
            checks={
                "postgres": db_detail,
                "redis": redis_detail,
            },
        )
        return JSONResponse(
            status_code=status.HTTP_200_OK if all_ready else status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )

    application.include_router(api_v1_router)
    return application


app = create_app()
