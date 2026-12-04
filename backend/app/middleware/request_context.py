"""Request context middleware propagating request/trace IDs and Prometheus HTTP metrics."""

import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.observability.metrics import (
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
)
from app.observability.tracing import get_current_trace_id


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach X-Request-ID / X-Trace-ID headers and record HTTP latency & status counts."""

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
        except Exception:
            route = request.scope.get("route")
            route_label = getattr(route, "path", "unmatched")
            if route_label != "/metrics":
                HTTP_REQUESTS_TOTAL.labels(
                    method=request.method,
                    route=route_label,
                    status_code="500",
                ).inc()
            raise

        duration = time.perf_counter() - start
        route = request.scope.get("route")
        route_label = getattr(route, "path", "unmatched")

        if route_label != "/metrics":
            HTTP_REQUESTS_TOTAL.labels(
                method=request.method,
                route=route_label,
                status_code=str(status_code),
            ).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(
                method=request.method,
                route=route_label,
            ).observe(duration)

        response.headers["X-Request-ID"] = request_id
        trace_id = get_current_trace_id()
        if trace_id:
            response.headers["X-Trace-ID"] = trace_id
        return response
