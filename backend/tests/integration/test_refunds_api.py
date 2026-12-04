"""Integration tests for Phase 2 FastAPI refund investigation and agent endpoints."""

import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Customer
from app.models.order import Order
from app.seeds.seed_data import DEV_DEFAULT_PASSWORD


async def _login_as(client: AsyncClient, email: str) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": DEV_DEFAULT_PASSWORD},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


async def test_refund_investigation_api_lifecycle(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    uid = uuid.uuid4().hex[:8].upper()
    cust = Customer(
        external_id=f"CUST-API-{uid}",
        email=f"api-{uid.lower()}@example.com",
        full_name="API Test User",
        tier="standard",
        account_age_days=200,
        lifetime_orders_count=4,
        lifetime_spend_cents=30000,
    )
    db_session.add(cust)
    await db_session.flush()
    now = datetime.now(UTC)
    order = Order(
        order_number=f"ORD-API-{uid}",
        customer_id=cust.id,
        status="delivered",
        total_amount_cents=6500,
        refunded_amount_cents=0,
        currency="USD",
        items=[{"sku": "API-1", "name": "API Item", "qty": 1, "unit_price_cents": 6500}],
        ordered_at=now - timedelta(days=7),
        delivered_at=now - timedelta(days=3),
    )
    db_session.add(order)
    await db_session.commit()

    headers = await _login_as(client, "analyst@resolveai.dev")

    inv_resp = await client.post(
        "/api/v1/refunds/investigate",
        headers=headers,
        json={
            "customer_email": cust.email,
            "order_ref": order.order_number,
            "reason_text": "Product arrived damaged and unusable.",
            "requested_amount_cents": 6500,
            "currency": "USD",
        },
    )
    assert inv_resp.status_code == 201
    inv_data = inv_resp.json()
    case_id = inv_data["case_id"]
    run_id = inv_data["run_id"]
    assert inv_data["status"] == "AUTO_RESOLVED"
    assert inv_data["workflow_status"] == "completed"

    case_resp = await client.get(f"/api/v1/refunds/{case_id}", headers=headers)
    assert case_resp.status_code == 200
    assert case_resp.json()["approved_amount_cents"] == 6500

    detail_resp = await client.get(f"/api/v1/refunds/{case_id}/investigation", headers=headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert len(detail["risk_assessments"]) == 1
    assert len(detail["transactions"]) == 1
    assert len(detail["messages"]) == 1

    status_resp = await client.get(f"/api/v1/refunds/{case_id}/status", headers=headers)
    assert status_resp.status_code == 200
    assert status_resp.json()["workflow_status"] == "completed"

    run_resp = await client.get(f"/api/v1/agent/runs/{run_id}", headers=headers)
    assert run_resp.status_code == 200
    assert run_resp.json()["step_count"] >= 7

    # Read-only paginated Case Directory endpoint
    list_resp = await client.get(
        "/api/v1/refunds",
        params={"status": "AUTO_RESOLVED", "q": order.order_number, "limit": 10, "offset": 0},
        headers=headers,
    )
    assert list_resp.status_code == 200
    list_data = list_resp.json()
    assert list_data["total"] >= 1
    assert any(item["id"] == case_id for item in list_data["items"])
