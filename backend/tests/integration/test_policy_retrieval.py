"""Integration tests for honest offline PostgreSQL FTS policy retrieval."""

from httpx import AsyncClient

from app.seeds.seed_data import DEV_DEFAULT_PASSWORD


async def test_policy_list_and_fts_search(client: AsyncClient) -> None:
    """Verify seeded policies are searchable via genuine PostgreSQL FTS."""
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@resolveai.dev", "password": DEV_DEFAULT_PASSWORD},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    list_resp = await client.get("/api/v1/policies", headers=headers)
    assert list_resp.status_code == 200
    policies = list_resp.json()
    assert len(policies) >= 6

    search_resp = await client.get(
        "/api/v1/policies/search",
        params={"q": "cracked broken physically damaged item", "category": "damaged", "top_k": 3},
        headers=headers,
    )
    assert search_resp.status_code == 200
    payload = search_resp.json()
    assert payload["retrieval_mode"] == "postgres_fts"
    assert len(payload["results"]) >= 1
    assert payload["results"][0]["policy"]["slug"] == "policy-damaged-item-30d"
