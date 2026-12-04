"""OpenTelemetry distributed tracing setup for FastAPI, SQLAlchemy, HTTPX, and workflows."""

import contextlib
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

_TRACING_CONFIGURED = False


def get_tracer(name: str = "resolveai") -> trace.Tracer:
    """Return an OpenTelemetry tracer instance."""
    return trace.get_tracer(name)


def get_current_trace_id() -> str | None:
    """Return active 32-char hex trace_id if a valid span is active."""
    span = trace.get_current_span()
    ctx = span.get_span_context() if span is not None else None
    if ctx is not None and ctx.is_valid:
        return format(ctx.trace_id, "032x")
    return None


def configure_tracing(
    app: FastAPI,
    *,
    engine: AsyncEngine | None = None,
    settings: Settings | None = None,
) -> bool:
    """Safely configure OpenTelemetry tracing and library instrumentors."""
    global _TRACING_CONFIGURED
    cfg = settings or get_settings()
    if not cfg.otel_enabled:
        return False

    try:
        if not _TRACING_CONFIGURED:
            resource = Resource.create({"service.name": cfg.otel_service_name})
            provider = TracerProvider(resource=resource)
            if cfg.otel_exporter_otlp_endpoint.strip():
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                    OTLPSpanExporter,
                )

                exporter = OTLPSpanExporter(endpoint=cfg.otel_exporter_otlp_endpoint)
                provider.add_span_processor(BatchSpanProcessor(exporter))
            trace.set_tracer_provider(provider)
            _TRACING_CONFIGURED = True

        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

        FastAPIInstrumentor.instrument_app(app, excluded_urls="/health,/ready,/metrics")
        HTTPXClientInstrumentor().instrument()

        if engine is not None:
            from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

            SQLAlchemyInstrumentor().instrument(
                engine=engine.sync_engine,
                enable_commenter=False,
            )
        return True
    except Exception as exc:
        logger.warning("OpenTelemetry setup failed (continuing without OTel): %s", exc)
        return False


@contextmanager
def trace_span(name: str, attributes: dict[str, Any] | None = None) -> Iterator[Any]:
    """Create a failure-isolated OpenTelemetry span without swallowing body exceptions."""
    span_cm: Any = None
    span: Any = None
    try:
        tracer = get_tracer()
        span_cm = tracer.start_as_current_span(name)
        span = span_cm.__enter__()
        for key, val in (attributes or {}).items():
            if val is not None:
                span.set_attribute(key, str(val))
    except Exception:
        span_cm = None
        span = None

    try:
        yield span
    finally:
        if span_cm is not None:
            with contextlib.suppress(Exception):
                span_cm.__exit__(*sys.exc_info())
