"""Integration tests for JWT authentication and RBAC enforcement."""

from httpx import AsyncClient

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


async def test_invalid_login_and_missing_token_rejected(client: AsyncClient) -> None:
    """Invalid password returns 401 and unauthenticated protected calls return 401."""
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "reviewer@resolveai.dev", "password": "wrong-password"},
    )
    assert bad_login.status_code == 401

    unauth_policies = await client.get("/api/v1/policies")
    assert unauth_policies.status_code == 401
