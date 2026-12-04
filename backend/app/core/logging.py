"""Structured logging configuration with request ID correlation."""

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from app.observability.tracing import get_current_trace_id

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)


def get_request_id() -> str | None:
    """Return the active request ID bound to the current async context."""
    return request_id_ctx.get()


class RequestContextFilter(logging.Filter):
    """Attach request_id and trace_id attributes to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get() or "-"
        record.trace_id = get_current_trace_id() or "-"
        return True


class StructuredJsonFormatter(logging.Formatter):
    """Render log records as single-line JSON without sensitive payload exposure."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
            "trace_id": getattr(record, "trace_id", "-"),
        }
        if record.exc_info:
            exc_cls = record.exc_info[0]
            payload["exception_type"] = exc_cls.__name__ if exc_cls else "Error"
            payload["traceback"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=True)


def configure_logging(log_level: str = "INFO") -> None:
    """Configure root logging once with request-ID correlation."""
    root_logger = logging.getLogger()
    level = getattr(logging, log_level.upper(), logging.INFO)
    root_logger.setLevel(level)

    if not root_logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(StructuredJsonFormatter())
        root_logger.addHandler(handler)

    context_filter = RequestContextFilter()
    for existing_handler in root_logger.handlers:
        has_filter = any(isinstance(f, RequestContextFilter) for f in existing_handler.filters)
        if not has_filter:
            existing_handler.addFilter(context_filter)
