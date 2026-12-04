"""Integration and security tests for Stage 2 & 3 human review lifecycle and resumption."""

import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.customer import Customer
from app.models.human_review import HumanReview
from app.models.order import Order
from app.models.refund_case import RefundCase
from app.models.refund_transaction import RefundTransaction
from app.models.review_event import ReviewEvent
from app.seeds.seed_data import DEV_DEFAULT_PASSWORD


async def _login(client: AsyncClient, email: str) -> tuple[dict[str, str], str]:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": DEV_DEFAULT_PASSWORD},
    )
    assert resp.status_code == 200
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]["id"]


async def _seed_escalated_case(
    client: AsyncClient,
    db_session: AsyncSession,
    *,
    amount_cents: int = 24000,
    tier: str = "standard",
    days_ago_delivered: int = 4,
) -> tuple[str, str, Order]:
    uid = uuid.uuid4().hex[:8].upper()
    cust = Customer(
        external_id=f"CUST-HR-{uid}",
        email=f"hr-{uid.lower()}@example.com",
        full_name=f"HR Customer {uid}",
        tier=tier,
        account_age_days=200,
        lifetime_orders_count=5,
        lifetime_spend_cents=60000,
    )
    db_session.add(cust)
    await db_session.flush()
    now = datetime.now(UTC)
    order = Order(
        order_number=f"ORD-HR-{uid}",
        customer_id=cust.id,
        status="delivered",
        total_amount_cents=amount_cents,
        refunded_amount_cents=0,
        currency="USD",
        items=[{"sku": "HR-1", "name": "HR Item", "qty": 1, "unit_price_cents": amount_cents}],
        ordered_at=now - timedelta(days=days_ago_delivered + 2),
        delivered_at=now - timedelta(days=days_ago_delivered),
    )
    db_session.add(order)
    await db_session.commit()

    analyst_headers, _ = await _login(client, "analyst@resolveai.dev")
    inv = await client.post(
        "/api/v1/refunds/investigate",
        headers=analyst_headers,
        json={
            "customer_email": cust.email,
            "order_ref": order.order_number,
            "reason_text": "Item arrived damaged and cracked.",
            "requested_amount_cents": amount_cents,
            "currency": "USD",
            "priority": "high",
        },
    )
    assert inv.status_code == 201
    case_id = inv.json()["case_id"]
    assert inv.json()["status"] == "PENDING_HUMAN"

    review = await db_session.scalar(
        select(HumanReview).where(HumanReview.case_id == uuid.UUID(case_id))
    )
    assert review is not None
    return case_id, str(review.id), order


async def test_complete_review_lifecycle_assign_info_escalate_approve_idempotent(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    case_id, review_id, _ = await _seed_escalated_case(client, db_session, amount_cents=24000)
    reviewer_headers, reviewer_id = await _login(client, "reviewer@resolveai.dev")
    senior_headers, _ = await _login(client, "senior@resolveai.dev")

    # 1. Queue listing with filtering & pagination
    q_resp = await client.get(
        "/api/v1/reviews",
        params={"status": "pending", "sort_by": "priority", "limit": 10, "offset": 0},
        headers=reviewer_headers,
    )
    assert q_resp.status_code == 200
    assert any(item["review_id"] == review_id for item in q_resp.json()["items"])

    # 2. Detail inspection separates AI recommendation vs deterministic decision & masks PII
    det_rev = await client.get(f"/api/v1/reviews/{review_id}", headers=reviewer_headers)
    assert det_rev.status_code == 200
    det_data = det_rev.json()
    assert det_data["ai_recommendation"] is not None
    assert det_data["deterministic_authorization_decision"]["decision"] == "ESCALATE_HUMAN"
    assert "email" not in det_data["customer"]

    det_sen = await client.get(f"/api/v1/reviews/{review_id}", headers=senior_headers)
    assert det_sen.status_code == 200
    assert "email" in det_sen.json()["customer"]

    # 3. Assign + optimistic concurrency check
    assign_resp = await client.post(
        f"/api/v1/reviews/{review_id}/assign",
        headers=reviewer_headers,
        json={"assignee_id": reviewer_id, "reason": "Claiming review", "expected_version": 1},
    )
    assert assign_resp.status_code == 200
    assert assign_resp.json()["version"] == 2

    stale_assign = await client.post(
        f"/api/v1/reviews/{review_id}/assign",
        headers=reviewer_headers,
        json={"assignee_id": reviewer_id, "reason": "Stale version", "expected_version": 1},
    )
    assert stale_assign.status_code == 409

    # 4. Request more information keeps checkpoint paused and does not execute refund
    info_resp = await client.post(
        f"/api/v1/reviews/{review_id}/request-information",
        headers=reviewer_headers,
        json={
            "reason": "Need packaging photo",
            "customer_prompt": "Please upload a photo of the damaged packaging.",
            "expected_version": 2,
        },
    )
    assert info_resp.status_code == 200
    assert info_resp.json()["review_status"] == "more_info_requested"
    assert info_resp.json()["case_status"] == "MORE_INFO_REQUIRED"

    # 5. Escalate to senior reviewer; standard reviewer is then blocked from approving
    esc_resp = await client.post(
        f"/api/v1/reviews/{review_id}/escalate",
        headers=reviewer_headers,
        json={"reason": "High-value damaged item", "target_role": "senior_reviewer"},
    )
    assert esc_resp.status_code == 200
    assert esc_resp.json()["review_status"] == "escalated"

    blocked_rev_approve = await client.post(
        f"/api/v1/reviews/{review_id}/approve",
        headers=reviewer_headers,
        json={"approved_amount_cents": 24000, "reason": "Reviewer attempt after escalation"},
    )
    assert blocked_rev_approve.status_code == 403

    # 6. Senior reviewer approves -> revalidates, executes simulated refund, resumes LangGraph
    approve_resp = await client.post(
        f"/api/v1/reviews/{review_id}/approve",
        headers=senior_headers,
        json={
            "approved_amount_cents": 24000,
            "reason": "Confirmed damage photo and order ledger.",
            "operator_notes": "Approved full amount.",
        },
    )
    assert approve_resp.status_code == 200
    app_data = approve_resp.json()
    assert app_data["case_status"] == "HUMAN_RESOLVED"
    assert app_data["workflow_status"] == "completed"
    assert app_data["idempotent_replay"] is False

    # 7. Duplicate approval request is idempotent and creates NO duplicate refund
    dup_resp = await client.post(
        f"/api/v1/reviews/{review_id}/approve",
        headers=senior_headers,
        json={"approved_amount_cents": 24000, "reason": "Duplicate click"},
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["idempotent_replay"] is True

    tx_count = await db_session.scalar(
        select(func.count(RefundTransaction.id)).where(
            RefundTransaction.case_id == uuid.UUID(case_id)
        )
    )
    assert tx_count == 1

    ev_count = await db_session.scalar(
        select(func.count(ReviewEvent.id)).where(
            ReviewEvent.review_id == uuid.UUID(review_id)
        )
    )
    assert ev_count is not None and ev_count >= 4

    resume_audit = await db_session.scalar(
        select(AuditLog).where(
            AuditLog.case_id == uuid.UUID(case_id),
            AuditLog.action == "WORKFLOW_RESUMED",
        )
    )
    assert resume_audit is not None


async def test_review_approval_blocked_when_order_already_refunded_and_reject_works(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    case_id, review_id, order = await _seed_escalated_case(client, db_session, amount_cents=20000)
    reviewer_headers, _ = await _login(client, "reviewer@resolveai.dev")

    # Simulate external ledger change making order already refunded before reviewer clicks approve
    db_order = await db_session.scalar(select(Order).where(Order.id == order.id))
    assert db_order is not None
    db_order.status = "refunded"
    db_order.refunded_amount_cents = db_order.total_amount_cents
    await db_session.commit()

    blocked = await client.post(
        f"/api/v1/reviews/{review_id}/approve",
        headers=reviewer_headers,
        json={"approved_amount_cents": 20000, "reason": "Attempting approval on refunded order"},
    )
    assert blocked.status_code == 422

    # Reviewer rejects instead -> resumes LangGraph to notify customer and mark REJECTED
    rej = await client.post(
        f"/api/v1/reviews/{review_id}/reject",
        headers=reviewer_headers,
        json={"reason": "Order was already refunded externally."},
    )
    assert rej.status_code == 200
    assert rej.json()["case_status"] == "REJECTED"
    assert rej.json()["workflow_status"] == "completed"


async def test_analyst_restricted_from_other_assigned_case(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    case_id, _, _ = await _seed_escalated_case(client, db_session, amount_cents=20000)
    analyst_headers, _ = await _login(client, "analyst@resolveai.dev")
    _, reviewer_id = await _login(client, "reviewer@resolveai.dev")

    case = await db_session.scalar(select(RefundCase).where(RefundCase.id == uuid.UUID(case_id)))
    assert case is not None
    case.assigned_to = uuid.UUID(reviewer_id)
    await db_session.commit()

    forbidden = await client.get(f"/api/v1/refunds/{case_id}", headers=analyst_headers)
    assert forbidden.status_code == 403
