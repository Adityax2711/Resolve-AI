"""Integration tests for JWT authentication, open-access role mode, and RBAC enforcement."""

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.seeds.seed_data import DEV_DEFAULT_PASSWORD


async def test_operator_login_and_me_endpoint(client: AsyncClient) -> None:
    """Seeded operator logs in, receives JWT, and fetches profile via /auth/me."""
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "reviewer@resolveai.dev", "password": DEV_DEFAULT_PASSWORD},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    assert login_resp.json()["user"]["role"] == "reviewer"

    me_resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "reviewer@resolveai.dev"


async def test_invalid_login_and_missing_token_rejected_when_auth_required(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Invalid password returns 401 and missing token returns 401 when AUTH_REQUIRED=true."""
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "reviewer@resolveai.dev", "password": "wrong-password"},
    )
    assert bad_login.status_code == 401

    monkeypatch.setenv("AUTH_REQUIRED", "true")
    get_settings.cache_clear()
    try:
        unauth_policies = await client.get("/api/v1/policies")
        assert unauth_policies.status_code == 401
    finally:
        monkeypatch.delenv("AUTH_REQUIRED", raising=False)
        get_settings.cache_clear()


async def test_no_login_mode_resolves_operator_role_and_enforces_rbac(client: AsyncClient) -> None:
    """In default open mode, X-Operator-Role selects active operator and enforces RBAC."""
    default_me = await client.get("/api/v1/auth/me")
    assert default_me.status_code == 200
    assert default_me.json()["role"] == "admin"

    analyst_me = await client.get("/api/v1/auth/me", headers={"X-Operator-Role": "analyst"})
    assert analyst_me.status_code == 200
    assert analyst_me.json()["role"] == "analyst"

    analyst_admin_users = await client.get(
        "/api/v1/admin/users",
        headers={"X-Operator-Role": "analyst"},
    )
    assert analyst_admin_users.status_code == 403

    invalid_role = await client.get(
        "/api/v1/auth/me",
        headers={"X-Operator-Role": "superroot"},
    )
    assert invalid_role.status_code == 403
