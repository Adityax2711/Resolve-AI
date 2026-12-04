"""Security hardening tests for headers, rate limiting, fail-closed Redis, errors, and auth."""

import logging
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.database import get_db_session
from app.core.logging import RequestContextFilter, request_id_ctx
from app.core.security import create_access_token
from app.main import create_app
from app.middleware.rate_limit import parse_trusted_networks, resolve_client_ip
from app.seeds.seed_data import DEV_DEFAULT_PASSWORD


def _make_test_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "app_env": "test",
        "seed_on_startup": False,
        "rate_limit_enabled": True,
        "rate_limit_fallback_mode": "fail_closed",
        "auth_rate_limit_per_minute": 20,
        "api_rate_limit_per_minute": 120,
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


async def test_security_headers_and_request_id_sanitization(client: AsyncClient) -> None:
    """Verify defensive headers, auth no-store, and safe X-Request-ID handling."""
    health_resp = await client.get("/health", headers={"X-Request-ID": "req-trace-123"})
    assert health_resp.status_code == 200
    assert health_resp.headers.get("X-Request-ID") == "req-trace-123"
    assert health_resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert health_resp.headers.get("X-Frame-Options") == "DENY"
    assert health_resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "camera=()" in health_resp.headers.get("Permissions-Policy", "")
    assert health_resp.headers.get("X-Permitted-Cross-Domain-Policies") == "none"

    # Malicious header with newline/space must be replaced with a fresh UUID
    bad_id_resp = await client.get("/health", headers={"X-Request-ID": "bad id; injected"})
    assert bad_id_resp.status_code == 200
    generated_id = bad_id_resp.headers.get("X-Request-ID", "")
    assert generated_id and generated_id != "bad id; injected"
    assert len(generated_id) >= 32

    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@resolveai.dev", "password": DEV_DEFAULT_PASSWORD},
    )
    assert login_resp.status_code == 200
    assert login_resp.headers.get("Cache-Control") == "no-store"
    assert login_resp.headers.get("Pragma") == "no-cache"


def test_structured_log_filter_attaches_request_id() -> None:
    """Verify RequestContextFilter binds request_id into structured LogRecord fields."""
    flt = RequestContextFilter()
    record = logging.LogRecord(
        name="resolveai.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Audit check",
        args=(),
        exc_info=None,
    )
    token = request_id_ctx.set("req-log-999")
    try:
        assert flt.filter(record) is True
        assert record.request_id == "req-log-999"  # type: ignore[attr-defined]
    finally:
        request_id_ctx.reset(token)


def test_trusted_proxy_ip_resolution_prevents_xff_spoofing() -> None:
    """Ignore spoofed X-Forwarded-For unless peer IP belongs to trusted_proxy_cidrs."""
    req_spoofed = SimpleNamespace(
        client=SimpleNamespace(host="198.51.100.10"),
        headers={"X-Forwarded-For": "203.0.113.50"},
    )
    assert resolve_client_ip(req_spoofed, parse_trusted_networks(["10.0.0.0/8"])) == "198.51.100.10"  # type: ignore[arg-type]

    req_proxied = SimpleNamespace(
        client=SimpleNamespace(host="10.10.1.5"),
        headers={"X-Forwarded-For": "1.1.1.1, 203.0.113.77, 10.20.0.2"},
    )
    assert resolve_client_ip(req_proxied, parse_trusted_networks(["10.0.0.0/8"])) == "203.0.113.77"  # type: ignore[arg-type]


async def test_auth_rate_limiting_enforced_with_redis(
    migrated_test_engine: AsyncEngine,
) -> None:
    """Verify Redis-backed rate limiting returns 429 and Retry-After once exceeded."""
    cfg = _make_test_settings(auth_rate_limit_per_minute=3)
    session_factory = async_sessionmaker(
        migrated_test_engine, class_=AsyncSession, expire_on_commit=False
    )

    async def _override_db():
        async with session_factory() as session:
            yield session

    with (
        patch("app.core.config.get_settings", return_value=cfg),
        patch("app.main.get_settings", return_value=cfg),
        patch("app.middleware.rate_limit.get_settings", return_value=cfg),
        patch("app.middleware.security.get_settings", return_value=cfg),
    ):
        app = create_app()
        app.dependency_overrides[get_db_session] = _override_db
        from app.core.redis import create_redis_client

        redis_client = create_redis_client()
        existing = await redis_client.keys("rl:*")
        if existing:
            await redis_client.delete(*existing)
        app.state.redis = redis_client

        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://testserver"
            ) as ac:
                for idx in range(3):
                    resp = await ac.post(
                        "/api/v1/auth/login",
                        json={"email": "analyst@resolveai.dev", "password": "WrongPassword!"},
                    )
                    assert resp.status_code == 401
                    assert resp.headers.get("X-RateLimit-Limit") == "3"
                    assert resp.headers.get("X-RateLimit-Remaining") == str(2 - idx)

                blocked = await ac.post(
                    "/api/v1/auth/login",
                    json={"email": "analyst@resolveai.dev", "password": "WrongPassword!"},
                )
                assert blocked.status_code == 429
                assert blocked.headers.get("Retry-After")
                assert blocked.headers.get("X-Request-ID")
                assert "Rate limit exceeded" in blocked.json()["detail"]
        finally:
            keys = await redis_client.keys("rl:*")
            if keys:
                await redis_client.delete(*keys)
            await redis_client.aclose()


async def test_rate_limit_fails_closed_when_redis_down_in_production_and_default(
    migrated_test_engine: AsyncEngine,
) -> None:
    """Verify protected endpoints fail closed (503) when Redis is unreachable."""
    prod_cfg = Settings(
        app_env="production",
        debug=False,
        jwt_secret_key="prod-super-strong-unique-secret-key-at-least-32-chars",
        cors_origins=["https://resolveai.example.com"],
        rate_limit_enabled=True,
        rate_limit_fallback_mode="fail_closed",
        seed_on_startup=False,
    )

    class _BrokenRedis:
        async def eval(self, *args: object, **kwargs: object) -> object:
            raise ConnectionError("Redis unreachable")

    with (
        patch("app.main.get_settings", return_value=prod_cfg),
        patch("app.middleware.rate_limit.get_settings", return_value=prod_cfg),
        patch("app.middleware.security.get_settings", return_value=prod_cfg),
    ):
        app = create_app()
        app.state.redis = _BrokenRedis()

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="https://testserver"
        ) as ac:
            resp = await ac.post(
                "/api/v1/auth/login",
                json={"email": "analyst@resolveai.dev", "password": DEV_DEFAULT_PASSWORD},
            )
            assert resp.status_code == 503
            assert resp.json()["detail"] == "Rate limit service unavailable"
            assert resp.headers.get("X-Request-ID")
            assert resp.headers.get("Strict-Transport-Security")


async def test_rate_limit_memory_fallback_works_only_when_explicitly_configured_in_test(
    migrated_test_engine: AsyncEngine,
) -> None:
    """Verify isolated test/dev explicit memory fallback enforces limits when Redis fails."""
    test_cfg = _make_test_settings(
        app_env="test",
        rate_limit_fallback_mode="memory",
        auth_rate_limit_per_minute=2,
    )
    session_factory = async_sessionmaker(
        migrated_test_engine, class_=AsyncSession, expire_on_commit=False
    )

    async def _override_db():
        async with session_factory() as session:
            yield session

    class _BrokenRedis:
        async def eval(self, *args: object, **kwargs: object) -> object:
            raise ConnectionError("Redis offline")

    with (
        patch("app.main.get_settings", return_value=test_cfg),
        patch("app.middleware.rate_limit.get_settings", return_value=test_cfg),
        patch("app.middleware.security.get_settings", return_value=test_cfg),
    ):
        app = create_app()
        app.dependency_overrides[get_db_session] = _override_db
        app.state.redis = _BrokenRedis()

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as ac:
            r1 = await ac.post(
                "/api/v1/auth/login",
                json={"email": "analyst@resolveai.dev", "password": "wrong"},
            )
            r2 = await ac.post(
                "/api/v1/auth/login",
                json={"email": "analyst@resolveai.dev", "password": "wrong"},
            )
            r3 = await ac.post(
                "/api/v1/auth/login",
                json={"email": "analyst@resolveai.dev", "password": "wrong"},
            )
            assert r1.status_code == 401
            assert r2.status_code == 401
            assert r3.status_code == 429


async def test_unhandled_exception_sanitized_and_http_exception_preserved() -> None:
    """Verify unexpected 500s hide tracebacks/secrets while HTTPExceptions keep semantics."""
    cfg = _make_test_settings(rate_limit_enabled=False)
    with (
        patch("app.main.get_settings", return_value=cfg),
        patch("app.middleware.rate_limit.get_settings", return_value=cfg),
        patch("app.middleware.security.get_settings", return_value=cfg),
    ):
        app = create_app()

        @app.get("/_test_boom")
        async def _boom() -> None:
            raise RuntimeError("postgresql://secret_user:secret_pass@db/prod leaked")

        @app.get("/_test_http_exc")
        async def _http_exc() -> None:
            raise HTTPException(status_code=418, detail="Explicit client semantic error")

        async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://testserver",
        ) as ac:
            boom_resp = await ac.get("/_test_boom", headers={"X-Request-ID": "err-req-42"})
            assert boom_resp.status_code == 500
            body = boom_resp.json()
            assert body == {"detail": "Internal server error", "request_id": "err-req-42"}
            assert "secret_pass" not in boom_resp.text
            assert boom_resp.headers.get("X-Request-ID") == "err-req-42"

            http_resp = await ac.get("/_test_http_exc")
            assert http_resp.status_code == 418
            assert http_resp.json()["detail"] == "Explicit client semantic error"


async def test_metrics_bearer_token_enforcement() -> None:
    """Verify optional METRICS_BEARER_TOKEN protects /metrics when configured."""
    cfg = _make_test_settings(metrics_bearer_token="prom-scrape-token-12345")
    with patch("app.main.get_settings", return_value=cfg):
        app = create_app()
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as ac:
            unauth = await ac.get("/metrics")
            assert unauth.status_code == 401

            wrong = await ac.get("/metrics", headers={"Authorization": "Bearer wrong"})
            assert wrong.status_code == 401

            ok = await ac.get(
                "/metrics",
                headers={"Authorization": "Bearer prom-scrape-token-12345"},
            )
            assert ok.status_code == 200
            assert "resolveai_" in ok.text or "http_requests_total" in ok.text


async def test_expired_jwt_and_refresh_reuse_race_revocation(client: AsyncClient) -> None:
    """Verify expired access JWT rejection and simultaneous/replayed refresh family revocation."""
    expired = create_access_token(
        subject="00000000-0000-0000-0000-000000000001",
        role="analyst",
        email="analyst@resolveai.dev",
        expires_minutes=-5,
    )
    expired_resp = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"}
    )
    assert expired_resp.status_code == 401

    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@resolveai.dev", "password": DEV_DEFAULT_PASSWORD},
    )
    assert login_resp.status_code == 200
    rt_1 = login_resp.json()["refresh_token"]

    # First refresh succeeds and rotates rt_1 -> rt_2
    r1 = await client.post("/api/v1/auth/refresh", json={"refresh_token": rt_1})
    assert r1.status_code == 200
    rt_2 = r1.json()["refresh_token"]

    # Replaying rt_1 (e.g. stolen token / concurrent race) fails and revokes family
    replay = await client.post("/api/v1/auth/refresh", json={"refresh_token": rt_1})
    assert replay.status_code == 401

    # rt_2 from the compromised family is now also revoked
    family_revoked = await client.post("/api/v1/auth/refresh", json={"refresh_token": rt_2})
    assert family_revoked.status_code == 401


async def test_authenticated_user_rate_limit_isolated_per_user(
    migrated_test_engine: AsyncEngine,
) -> None:
    """Verify API rate limiting isolates authenticated operators independently on the same IP."""
    cfg = _make_test_settings(api_rate_limit_per_minute=2, auth_rate_limit_per_minute=50)
    with (
        patch("app.core.config.get_settings", return_value=cfg),
        patch("app.main.get_settings", return_value=cfg),
        patch("app.middleware.rate_limit.get_settings", return_value=cfg),
        patch("app.middleware.security.get_settings", return_value=cfg),
    ):
        app = create_app()
        session_factory = async_sessionmaker(
            migrated_test_engine, class_=AsyncSession, expire_on_commit=False
        )

        async def _override_db():
            async with session_factory() as session:
                yield session

        from app.core.redis import create_redis_client

        app.dependency_overrides[get_db_session] = _override_db
        redis_client = create_redis_client()
        existing = await redis_client.keys("rl:*")
        if existing:
            await redis_client.delete(*existing)
        app.state.redis = redis_client

        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://testserver"
            ) as ac:
                login_a = await ac.post(
                    "/api/v1/auth/login",
                    json={"email": "analyst@resolveai.dev", "password": DEV_DEFAULT_PASSWORD},
                )
                login_b = await ac.post(
                    "/api/v1/auth/login",
                    json={"email": "reviewer@resolveai.dev", "password": DEV_DEFAULT_PASSWORD},
                )
                tok_a = login_a.json()["access_token"]
                tok_b = login_b.json()["access_token"]

                assert (
                    await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_a}"})
                ).status_code == 200
                assert (
                    await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_a}"})
                ).status_code == 200
                assert (
                    await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_a}"})
                ).status_code == 429

                # Operator B on the same IP still has full API quota
                assert (
                    await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_b}"})
                ).status_code == 200
        finally:
            keys = await redis_client.keys("rl:*")
            if keys:
                await redis_client.delete(*keys)
            await redis_client.aclose()
