"""Integration tests for /health and /ready endpoints."""

from httpx import AsyncClient


async def test_health_endpoint_returns_ok(client: AsyncClient) -> None:
    """Liveness endpoint reports service status and offline defaults."""
    resp = await client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["service"] == "ResolveAI"
    assert body["llm_provider"] == "mock"
    assert body["retrieval_mode"] == "postgres_fts"


async def test_ready_endpoint_verifies_postgres_and_redis(client: AsyncClient) -> None:
    """Readiness endpoint returns 200 when Postgres + pgvector and Redis are reachable."""
    resp = await client.get("/ready")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ready"
    assert body["checks"]["postgres"] == "ok"
    assert body["checks"]["redis"] == "ok"


async def test_ready_endpoint_returns_503_when_redis_unavailable(
    client: AsyncClient,
    monkeypatch,
) -> None:
    """Readiness endpoint returns 503 if a backing dependency fails."""

    async def _failing_redis(_client):  # type: ignore[no-untyped-def]
        return False, "redis check failed: ConnectionError"

    monkeypatch.setattr("app.main.check_redis_readiness", _failing_redis)
    resp = await client.get("/ready")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["postgres"] == "ok"
    assert "redis check failed" in body["checks"]["redis"]
