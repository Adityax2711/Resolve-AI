"""ResolveAI FastAPI application entrypoint."""

import asyncio
import logging
import secrets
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
from app.core.logging import configure_logging
from app.core.migrations import ensure_migrations_applied
from app.core.redis import check_redis_readiness, create_redis_client
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.request_context import RequestContextMiddleware
from app.middleware.security import SecurityHeadersMiddleware
from app.observability.langfuse import get_langfuse_tracker
from app.observability.metrics import render_prometheus_metrics
from app.observability.tracing import configure_tracing
from app.schemas.common import HealthResponse, ReadinessResponse
from app.seeds.seed_data import seed_database

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage Redis client, optional startup seeding, and clean resource shutdown."""
    settings = get_settings()
    app.state.redis = create_redis_client()
    app.state.db_session_factory = AsyncSessionLocal
    app.state.database_url = settings.database_url

    if settings.auto_run_migrations:
        await ensure_migrations_applied(engine)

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
    configure_logging(settings.log_level)

    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "Autonomous customer refund resolution platform with human-in-the-loop controls"
        ),
        lifespan=lifespan,
    )

    # Middleware execution order (outer -> inner):
    # RequestContext -> SecurityHeaders -> CORS -> RateLimit -> Router
    application.add_middleware(RateLimitMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Trace-ID"],
        expose_headers=[
            "X-Request-ID",
            "X-Trace-ID",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Reset",
            "Retry-After",
        ],
    )
    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(RequestContextMiddleware)
    configure_tracing(application, engine=engine, settings=settings)

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        """Sanitize unexpected errors without leaking traces, SQL details, or paths."""
        request_id = getattr(request.state, "request_id", None)
        logger.exception(
            "Unhandled server exception on %s %s (%s) [request_id=%s]",
            request.method,
            request.url.path,
            exc.__class__.__name__,
            request_id or "-",
        )
        headers: dict[str, str] = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
        }
        if request_id:
            headers["X-Request-ID"] = str(request_id)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "detail": "Internal server error",
                "request_id": request_id,
            },
            headers=headers,
        )

    @application.get("/metrics", include_in_schema=False)
    async def prometheus_metrics(request: Request) -> Response:
        """Expose Prometheus metrics for scraping (optionally bearer-protected)."""
        cfg = get_settings()
        if not cfg.metrics_enabled:
            return Response(status_code=status.HTTP_404_NOT_FOUND)
        if cfg.metrics_bearer_token:
            auth_hdr = request.headers.get("Authorization", "")
            expected = f"Bearer {cfg.metrics_bearer_token}"
            if not secrets.compare_digest(auth_hdr, expected):
                return Response(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    headers={"WWW-Authenticate": "Bearer"},
                )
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
