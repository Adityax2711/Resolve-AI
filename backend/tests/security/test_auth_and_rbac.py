"""Integration and security tests for JWT auth, refresh rotation, and RBAC."""

import uuid

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Permission, has_permission
from app.core.security import create_access_token
from app.models.audit_log import AuditLog
from app.seeds.seed_data import DEV_DEFAULT_PASSWORD


async def _login(client: AsyncClient, email: str, password: str = DEV_DEFAULT_PASSWORD) -> dict:
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return resp.json()  # type: ignore[no-any-return]


def test_permission_matrix_defaults_deny() -> None:
    assert has_permission("analyst", Permission.CASE_READ) is True
    assert has_permission("analyst", Permission.REVIEW_DECIDE) is False
    assert has_permission("reviewer", Permission.REVIEW_DECIDE) is True
    assert has_permission("reviewer", Permission.REVIEW_SENIOR_DECIDE) is False
    assert has_permission("senior_reviewer", Permission.REVIEW_SENIOR_DECIDE) is True
    assert has_permission("senior_reviewer", Permission.ADMIN_USERS_MANAGE) is False
    assert has_permission("admin", Permission.ADMIN_USERS_MANAGE) is True
    assert has_permission("unknown_role", Permission.CASE_READ) is False


async def test_public_registration_always_creates_analyst_and_forbids_role_field(
    client: AsyncClient,
) -> None:
    email = f"new-analyst-{uuid.uuid4().hex[:8]}@example.com"

    # Attempting to supply role in public registration must be rejected
    escalate_attempt = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Attempt Admin",
            "password": "VeryStrongPassword!2026",
            "role": "admin",
        },
    )
    assert escalate_attempt.status_code == 422

    reg_resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "New Analyst",
            "password": "VeryStrongPassword!2026",
        },
    )
    assert reg_resp.status_code == 201
    data = reg_resp.json()
    assert data["user"]["role"] == "analyst"
    assert data["access_token"]
    assert data["refresh_token"]

    # Duplicate email rejected
    dup_resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "New Analyst",
            "password": "VeryStrongPassword!2026",
        },
    )
    assert dup_resp.status_code == 409


async def test_refresh_rotation_reuse_detection_and_logout(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    email = f"rot-user-{uuid.uuid4().hex[:8]}@example.com"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Rotation User", "password": "VeryStrongPassword!2026"},
    )
    assert reg.status_code == 201
    tokens1 = reg.json()

    # Rotate refresh token
    ref_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens1["refresh_token"]},
    )
    assert ref_resp.status_code == 200
    tokens2 = ref_resp.json()
    assert tokens2["refresh_token"] != tokens1["refresh_token"]

    # Replay old rotated token -> triggers family revocation
    reuse_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens1["refresh_token"]},
    )
    assert reuse_resp.status_code == 401

    # Even tokens2 in same family is now revoked
    blocked_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens2["refresh_token"]},
    )
    assert blocked_resp.status_code == 401

    # Fresh login + logout revokes token
    tokens3 = await _login(client, email, "VeryStrongPassword!2026")
    logout_resp = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {tokens3['access_token']}"},
        json={"refresh_token": tokens3["refresh_token"]},
    )
    assert logout_resp.status_code == 200
    assert logout_resp.json()["revoked_count"] >= 1

    post_logout = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens3["refresh_token"]},
    )
    assert post_logout.status_code == 401

    reuse_audit = await db_session.scalar(
        select(AuditLog).where(AuditLog.action == "TOKEN_REUSE_DETECTED")
    )
    assert reuse_audit is not None


async def test_expired_and_invalid_tokens_rejected(client: AsyncClient) -> None:
    expired_token = create_access_token(
        subject="00000000-0000-0000-0000-000000000001",
        role="analyst",
        email="analyst@resolveai.dev",
        expires_minutes=-5,
    )
    resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert resp.status_code == 401

    bad_resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-jwt"},
    )
    assert bad_resp.status_code == 401


async def test_rbac_admin_user_management_and_inactive_user(client: AsyncClient) -> None:
    analyst_tokens = await _login(client, "analyst@resolveai.dev")
    reviewer_tokens = await _login(client, "reviewer@resolveai.dev")
    admin_tokens = await _login(client, "admin@resolveai.dev")

    # Analyst & reviewer cannot access admin endpoints
    assert (
        await client.get(
            "/api/v1/admin/users",
            headers={"Authorization": f"Bearer {analyst_tokens['access_token']}"},
        )
    ).status_code == 403

    # Register a disposable user to promote and deactivate
    email = f"managed-{uuid.uuid4().hex[:8]}@example.com"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Managed User", "password": "VeryStrongPassword!2026"},
    )
    target_id = reg.json()["user"]["id"]

    # Reviewer cannot promote user
    assert (
        await client.patch(
            f"/api/v1/admin/users/{target_id}/role",
            headers={"Authorization": f"Bearer {reviewer_tokens['access_token']}"},
            json={"role": "reviewer", "reason": "Unauthorized attempt"},
        )
    ).status_code == 403

    # Admin cannot modify own role
    admin_id = admin_tokens["user"]["id"]
    assert (
        await client.patch(
            f"/api/v1/admin/users/{admin_id}/role",
            headers={"Authorization": f"Bearer {admin_tokens['access_token']}"},
            json={"role": "analyst", "reason": "Self downgrade"},
        )
    ).status_code == 403

    # Admin promotes target user
    promote = await client.patch(
        f"/api/v1/admin/users/{target_id}/role",
        headers={"Authorization": f"Bearer {admin_tokens['access_token']}"},
        json={"role": "reviewer", "reason": "Completed reviewer onboarding"},
    )
    assert promote.status_code == 200
    assert promote.json()["role"] == "reviewer"

    # Admin deactivates target user -> login and refresh fail
    deactivate = await client.patch(
        f"/api/v1/admin/users/{target_id}/status",
        headers={"Authorization": f"Bearer {admin_tokens['access_token']}"},
        json={"is_active": False, "reason": "Account offboarded"},
    )
    assert deactivate.status_code == 200
    assert deactivate.json()["is_active"] is False

    login_inactive = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "VeryStrongPassword!2026"},
    )
    assert login_inactive.status_code == 401


async def test_httponly_cookie_refresh_and_logout_flow(client: AsyncClient) -> None:
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@resolveai.dev", "password": DEV_DEFAULT_PASSWORD},
    )
    assert login_resp.status_code == 200
    assert "resolveai_refresh_token" in login_resp.cookies
    set_cookie_hdr = login_resp.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie_hdr

    # Refresh using HttpOnly cookie on client jar with empty body
    client.cookies.set("resolveai_refresh_token", login_resp.cookies["resolveai_refresh_token"])
    refresh_resp = await client.post("/api/v1/auth/refresh")
    assert refresh_resp.status_code == 200
    new_access = refresh_resp.json()["access_token"]
    new_cookie = refresh_resp.cookies["resolveai_refresh_token"]

    client.cookies.set("resolveai_refresh_token", new_cookie)
    logout_resp = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert logout_resp.status_code == 200
    assert logout_resp.json()["revoked_count"] >= 1
