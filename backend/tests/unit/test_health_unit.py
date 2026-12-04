"""Unit tests for FastAPI /health, /ready, and auth guard behavior without external DB."""

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.database import get_db_session
from app.main import create_app


class _DummySession:
    pass


class _DummyRedis:
    async def aclose(self) -> None:
        return None

    async def eval(self, *_args: object, **_kwargs: object) -> list[int]:
        return [1, 60]


async def test_health_endpoint_unit() -> None:
    """Verify /health returns 200 with configured offline defaults."""
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        resp = await ac.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["llm_provider"] == "mock"
    assert data["retrieval_mode"] == "postgres_fts"


async def test_ready_endpoint_unit_ready_and_degraded(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Verify /ready returns 200 when both checks pass and 503 when a dependency fails."""
    app = create_app()

    async def _override_db() -> AsyncIterator[_DummySession]:
        yield _DummySession()

    app.dependency_overrides[get_db_session] = _override_db
    app.state.redis = _DummyRedis()

    async def _ok_db(_session):  # type: ignore[no-untyped-def]
        return True, "ok"

    async def _ok_redis(_client):  # type: ignore[no-untyped-def]
        return True, "ok"

    monkeypatch.setattr("app.main.check_database_readiness", _ok_db)
    monkeypatch.setattr("app.main.check_redis_readiness", _ok_redis)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        ok_resp = await ac.get("/ready")
        assert ok_resp.status_code == 200
        assert ok_resp.json() == {
            "status": "ready",
            "checks": {"postgres": "ok", "redis": "ok"},
        }

        async def _down_db(_session):  # type: ignore[no-untyped-def]
            return False, "database check failed: ConnectionRefusedError"

        monkeypatch.setattr("app.main.check_database_readiness", _down_db)
        fail_resp = await ac.get("/ready")
        assert fail_resp.status_code == 503
        assert fail_resp.json()["status"] == "not_ready"

    app.dependency_overrides.clear()


async def test_protected_routes_require_bearer_token_when_auth_enabled_unit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify protected endpoints reject missing tokens when AUTH_REQUIRED=true."""
    from app.core.config import get_settings

    monkeypatch.setenv("AUTH_REQUIRED", "true")
    get_settings.cache_clear()
    try:
        app = create_app()

        async def _override_db() -> AsyncIterator[_DummySession]:
            yield _DummySession()

        app.dependency_overrides[get_db_session] = _override_db
        app.state.redis = _DummyRedis()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
            resp_policies = await ac.get("/api/v1/policies")
            resp_me = await ac.get("/api/v1/auth/me")
        app.dependency_overrides.clear()

        assert resp_policies.status_code == 401
        assert resp_me.status_code == 401
    finally:
        monkeypatch.delenv("AUTH_REQUIRED", raising=False)
        get_settings.cache_clear()


async def test_open_access_rejects_invalid_operator_role_header_unit() -> None:
    """Verify invalid X-Operator-Role header is rejected in open-access mode."""
    app = create_app()

    async def _override_db() -> AsyncIterator[_DummySession]:
        yield _DummySession()

    app.dependency_overrides[get_db_session] = _override_db
    app.state.redis = _DummyRedis()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        resp = await ac.get("/api/v1/auth/me", headers={"X-Operator-Role": "invalid_role"})
    app.dependency_overrides.clear()

    assert resp.status_code == 403
