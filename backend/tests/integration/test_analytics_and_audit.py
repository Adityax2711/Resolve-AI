"""Integration tests for analytics and read-only redacted audit APIs."""

import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Customer
from app.models.order import Order
from app.seeds.seed_data import DEV_DEFAULT_PASSWORD


async def _login(client: AsyncClient, email: str) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": DEV_DEFAULT_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def test_analytics_currency_separation_and_role_restrictions(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    analyst_headers = await _login(client, "analyst@resolveai.dev")
    reviewer_headers = await _login(client, "reviewer@resolveai.dev")

    # Create one USD and one EUR eligible order to verify currencies are never mixed
    for currency, amt in (("USD", 3100), ("EUR", 4200)):
        uid = uuid.uuid4().hex[:8].upper()
        cust = Customer(
            external_id=f"CUST-AN-{uid}",
            email=f"an-{uid.lower()}@example.com",
            full_name="Analytics User",
            tier="standard",
            account_age_days=250,
            lifetime_orders_count=3,
            lifetime_spend_cents=25000,
        )
        db_session.add(cust)
        await db_session.flush()
        now = datetime.now(UTC)
        order = Order(
            order_number=f"ORD-AN-{uid}",
            customer_id=cust.id,
            status="delivered",
            total_amount_cents=amt,
            refunded_amount_cents=0,
            currency=currency,
            items=[{"sku": "AN-1", "name": "Analytics Item", "qty": 1, "unit_price_cents": amt}],
            ordered_at=now - timedelta(days=6),
            delivered_at=now - timedelta(days=2),
        )
        db_session.add(order)
        await db_session.commit()

        inv = await client.post(
            "/api/v1/refunds/investigate",
            headers=analyst_headers,
            json={
                "customer_email": cust.email,
                "order_ref": order.order_number,
                "reason_text": "Item arrived damaged.",
                "requested_amount_cents": amt,
                "currency": currency,
            },
        )
        assert inv.status_code == 201
        assert inv.json()["status"] == "AUTO_RESOLVED"

    ov = await client.get("/api/v1/analytics/overview", headers=analyst_headers)
    assert ov.status_code == 200
    assert ov.json()["total_cases"] >= 2
    currencies_in_ov = {
        row["currency"] for row in ov.json()["simulated_refund_totals_by_currency"]
    }
    assert {"USD", "EUR"}.issubset(currencies_in_ov)

    ref = await client.get("/api/v1/analytics/refunds", headers=analyst_headers)
    assert ref.status_code == 200
    assert len(ref.json()["amounts_by_currency"]) >= 2

    risk = await client.get("/api/v1/analytics/risk-distribution", headers=analyst_headers)
    assert risk.status_code == 200
    assert risk.json()["low_count"] >= 2

    inv_an = await client.get("/api/v1/analytics/investigations", headers=analyst_headers)
    assert inv_an.status_code == 200
    assert inv_an.json()["completed_runs"] >= 2

    # Analyst receives empty reviewer_workload; reviewer sees workload breakdown
    rev_analyst = await client.get("/api/v1/analytics/reviews", headers=analyst_headers)
    assert rev_analyst.status_code == 200
    assert rev_analyst.json()["reviewer_workload"] == []

    rev_reviewer = await client.get("/api/v1/analytics/reviews", headers=reviewer_headers)
    assert rev_reviewer.status_code == 200


async def test_audit_api_rbac_pagination_redaction_and_read_only(client: AsyncClient) -> None:
    analyst_headers = await _login(client, "analyst@resolveai.dev")
    senior_headers = await _login(client, "senior@resolveai.dev")

    # Analyst denied audit-logs
    denied = await client.get("/api/v1/audit-logs", headers=analyst_headers)
    assert denied.status_code == 403

    # Senior reviewer permitted with pagination & email redaction
    audit_list = await client.get(
        "/api/v1/audit-logs",
        params={"action": "OPERATOR_LOGIN", "limit": 5, "offset": 0},
        headers=senior_headers,
    )
    assert audit_list.status_code == 200
    items = audit_list.json()["items"]
    assert len(items) >= 1
    first_event_id = items[0]["event_id"]
    assert items[0]["details"].get("email") == "[REDACTED]"

    single = await client.get(f"/api/v1/audit-logs/{first_event_id}", headers=senior_headers)
    assert single.status_code == 200
    assert single.json()["event_id"] == first_event_id

    # Public API does not allow modifying or deleting historical audit events
    del_resp = await client.delete(
        f"/api/v1/audit-logs/{first_event_id}",
        headers=senior_headers,
    )
    assert del_resp.status_code == 405
