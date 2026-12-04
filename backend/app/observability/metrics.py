"""Prometheus metrics registry with strict low-cardinality labels."""

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

# HTTP metrics
HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests handled by ResolveAI backend",
    ["method", "route", "status_code"],
)
HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "route"],
)

# Refund & transaction metrics
REFUND_CASES_TOTAL = Counter(
    "refund_cases_total",
    "Total refund investigation cases by category and outcome",
    ["category", "outcome"],
)
SIMULATED_REFUNDS_TOTAL = Counter(
    "simulated_refunds_total",
    "Total simulated refund executions",
    ["currency", "authorization_source"],
)
REFUND_FAILURES_TOTAL = Counter(
    "refund_failures_total",
    "Total refund execution or authorization failures",
    ["reason"],
)

# Investigation workflow metrics
INVESTIGATION_RUNS_TOTAL = Counter(
    "investigation_runs_total",
    "Total LangGraph investigation workflow executions",
    ["status"],
)
INVESTIGATION_DURATION_SECONDS = Histogram(
    "investigation_duration_seconds",
    "End-to-end investigation workflow execution duration in seconds",
    ["status"],
)
INVESTIGATION_FAILURES_TOTAL = Counter(
    "investigation_failures_total",
    "Total investigation workflow node failures",
    ["node"],
)

# Human review metrics
PENDING_REVIEWS_GAUGE = Gauge(
    "pending_reviews",
    "Current number of active pending human reviews",
)
REVIEW_DECISIONS_TOTAL = Counter(
    "review_decisions_total",
    "Total human review decisions",
    ["decision", "reviewer_role"],
)
REVIEW_DURATION_SECONDS = Histogram(
    "review_duration_seconds",
    "Human review turnaround time in seconds",
    ["decision"],
)

# AI / LLM metrics
LLM_REQUESTS_TOTAL = Counter(
    "llm_requests_total",
    "Total LLM provider invocations",
    ["provider", "operation", "status"],
)
LLM_REQUEST_DURATION_SECONDS = Histogram(
    "llm_request_duration_seconds",
    "LLM provider call latency in seconds",
    ["provider", "operation"],
)
LLM_ERRORS_TOTAL = Counter(
    "llm_errors_total",
    "Total LLM provider errors",
    ["provider", "error_type"],
)
LLM_TOKENS_TOTAL = Counter(
    "llm_tokens_total",
    "Total LLM tokens reported by providers",
    ["provider", "token_type"],
)

# Infrastructure error counters
DB_ERRORS_TOTAL = Counter(
    "database_errors_total",
    "Total database operation errors observed",
    ["operation"],
)
REDIS_ERRORS_TOTAL = Counter(
    "redis_errors_total",
    "Total Redis operation errors observed",
    ["operation"],
)


def render_prometheus_metrics() -> tuple[bytes, str]:
    """Return Prometheus exposition payload and content-type header."""
    return generate_latest(), CONTENT_TYPE_LATEST
