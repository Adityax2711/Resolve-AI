"""Concurrency, row-locking, and DB-state verification tests for investigations & reviews."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.models.customer import Customer
from app.models.human_review import HumanReview
from app.models.order import Order
from app.models.refund_case import RefundCase
from app.models.refund_transaction import RefundTransaction
from app.models.risk_assessment import RiskAssessment
from app.schemas.tools import CreateRefundInput
from app.seeds.seed_data import DEV_DEFAULT_PASSWORD
from app.tools.refund_tools import create_refund


async def _seed_case_order(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    total_amount_cents: int,
    tier: str = "standard",
) -> tuple[Customer, Order]:
    uid = uuid.uuid4().hex[:8].upper()
    async with session_factory() as session:
        cust = Customer(
            external_id=f"CUST-C-{uid}",
            email=f"conc-{uid.lower()}@example.com",
            full_name=f"Concurrent User {uid}",
            tier=tier,
            account_age_days=400,
            lifetime_orders_count=8,
            lifetime_spend_cents=90000,
        )
        session.add(cust)
        await session.flush()

        now = datetime.now(UTC)
        order = Order(
            order_number=f"ORD-C-{uid}",
            customer_id=cust.id,
            status="delivered",
            total_amount_cents=total_amount_cents,
            refunded_amount_cents=0,
            currency="USD",
            items=[
                {
                    "sku": "CONC-1",
                    "name": "Concurrent Item",
                    "qty": 1,
                    "unit_price_cents": total_amount_cents,
                }
            ],
            ordered_at=now - timedelta(days=8),
            delivered_at=now - timedelta(days=4),
        )
        session.add(order)
        await session.commit()
        await session.refresh(cust)
        await session.refresh(order)
        return cust, order


async def _login_headers(client: AsyncClient, email: str) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": DEV_DEFAULT_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def test_concurrent_duplicate_investigations_single_case_and_single_tx(
    client: AsyncClient,
    migrated_test_engine: AsyncEngine,
) -> None:
    """Concurrent POST /refunds/investigate calls with same idempotency_key create 1 case & 1 tx."""
    session_factory = async_sessionmaker(
        migrated_test_engine, class_=AsyncSession, expire_on_commit=False
    )
    cust, order = await _seed_case_order(session_factory, total_amount_cents=5500)
    headers = await _login_headers(client, "analyst@resolveai.dev")
    idem_key = f"conc-inv-{uuid.uuid4()}"

    payload = {
        "customer_email": cust.email,
        "order_ref": order.order_number,
        "reason_text": "My package arrived damaged and cracked inside the box.",
        "requested_amount_cents": 5500,
        "currency": "USD",
        "priority": "medium",
        "idempotency_key": idem_key,
        "is_simulation": True,
    }

    responses = await asyncio.gather(
        *[
            client.post("/api/v1/refunds/investigate", json=payload, headers=headers)
            for _ in range(4)
        ]
    )

    for r in responses:
        assert r.status_code in (200, 201), f"Unexpected status {r.status_code}: {r.text}"

    case_ids = {r.json()["case_id"] for r in responses}
    assert len(case_ids) == 1
    case_id = uuid.UUID(next(iter(case_ids)))

    # Verify exact PostgreSQL database state after all concurrent calls settle
    async with session_factory() as verify_session:
        case_count = await verify_session.scalar(
            select(func.count())
            .select_from(RefundCase)
            .where(RefundCase.idempotency_key == idem_key)
        )
        tx_count = await verify_session.scalar(
            select(func.count())
            .select_from(RefundTransaction)
            .where(RefundTransaction.case_id == case_id)
        )
        db_order = await verify_session.scalar(select(Order).where(Order.id == order.id))
        db_case = await verify_session.scalar(select(RefundCase).where(RefundCase.id == case_id))

        assert case_count == 1
        assert tx_count == 1
        assert db_order is not None
        assert db_order.refunded_amount_cents == 5500
        assert db_order.status == "refunded"
        assert db_case is not None
        assert db_case.status == "AUTO_RESOLVED"


async def test_simultaneous_review_approvals_with_and_without_version_lock(
    client: AsyncClient,
    migrated_test_engine: AsyncEngine,
) -> None:
    """Simultaneous human review approvals must execute at most ONE refund transaction."""
    session_factory = async_sessionmaker(
        migrated_test_engine, class_=AsyncSession, expire_on_commit=False
    )
    analyst_headers = await _login_headers(client, "analyst@resolveai.dev")
    reviewer_headers = await _login_headers(client, "reviewer@resolveai.dev")

    # 1. Optimistic version conflict scenario (>150 USD cap triggers human review)
    cust1, order1 = await _seed_case_order(session_factory, total_amount_cents=28000)
    inv1 = await client.post(
        "/api/v1/refunds/investigate",
        json={
            "customer_email": cust1.email,
            "order_ref": order1.order_number,
            "reason_text": "Damaged monitor screen on delivery, requesting full refund.",
            "requested_amount_cents": 28000,
            "currency": "USD",
            "priority": "high",
            "idempotency_key": f"conc-rev-v-{uuid.uuid4()}",
            "is_simulation": True,
        },
        headers=analyst_headers,
    )
    assert inv1.status_code == 201
    case1_id = uuid.UUID(inv1.json()["case_id"])
    assert inv1.json()["status"] == "PENDING_HUMAN"

    async with session_factory() as s:
        rev1 = await s.scalar(select(HumanReview).where(HumanReview.case_id == case1_id))
        assert rev1 is not None
        rev1_id = rev1.id
        rev1_version = rev1.version

    # 3 concurrent approvals carrying the same expected_version -> 1 wins, 2 get 409 Conflict
    approve_v_responses = await asyncio.gather(
        *[
            client.post(
                f"/api/v1/reviews/{rev1_id}/approve",
                json={
                    "approved_amount_cents": 28000,
                    "reason": "Verified damage claim and order balance",
                    "operator_notes": "Concurrent approval race test",
                    "expected_version": rev1_version,
                },
                headers=reviewer_headers,
            )
            for _ in range(3)
        ]
    )
    statuses_v = sorted(r.status_code for r in approve_v_responses)
    assert statuses_v == [200, 409, 409], f"Unexpected statuses: {statuses_v}"

    async with session_factory() as verify_s:
        tx1_count = await verify_s.scalar(
            select(func.count())
            .select_from(RefundTransaction)
            .where(RefundTransaction.case_id == case1_id)
        )
        db_order1 = await verify_s.scalar(select(Order).where(Order.id == order1.id))
        db_rev1 = await verify_s.scalar(select(HumanReview).where(HumanReview.id == rev1_id))
        db_case1 = await verify_s.scalar(select(RefundCase).where(RefundCase.id == case1_id))

        assert tx1_count == 1
        assert db_order1 is not None and db_order1.refunded_amount_cents == 28000
        assert db_rev1 is not None and db_rev1.authorization_consumed is True
        assert db_case1 is not None and db_case1.status == "HUMAN_RESOLVED"

    # 2. Double-click concurrent approval WITHOUT expected_version -> zero 500s, single payout
    cust2, order2 = await _seed_case_order(session_factory, total_amount_cents=24000)
    inv2 = await client.post(
        "/api/v1/refunds/investigate",
        json={
            "customer_email": cust2.email,
            "order_ref": order2.order_number,
            "reason_text": "Damaged unit delivered, requires manual review.",
            "requested_amount_cents": 24000,
            "currency": "USD",
            "priority": "high",
            "idempotency_key": f"conc-rev-nv-{uuid.uuid4()}",
            "is_simulation": True,
        },
        headers=analyst_headers,
    )
    assert inv2.status_code == 201
    case2_id = uuid.UUID(inv2.json()["case_id"])

    async with session_factory() as s:
        rev2 = await s.scalar(select(HumanReview).where(HumanReview.case_id == case2_id))
        assert rev2 is not None
        rev2_id = rev2.id

    approve_nv_responses = await asyncio.gather(
        *[
            client.post(
                f"/api/v1/reviews/{rev2_id}/approve",
                json={
                    "approved_amount_cents": 24000,
                    "reason": "Simultaneous double-click approval test",
                    "operator_notes": "Verify single payout under race",
                },
                headers=reviewer_headers,
            )
            for _ in range(3)
        ]
    )
    for r in approve_nv_responses:
        assert r.status_code == 200, f"Unexpected failure {r.status_code}: {r.text}"

    async with session_factory() as verify_s2:
        tx2_count = await verify_s2.scalar(
            select(func.count())
            .select_from(RefundTransaction)
            .where(RefundTransaction.case_id == case2_id)
        )
        db_order2 = await verify_s2.scalar(select(Order).where(Order.id == order2.id))
        db_rev2 = await verify_s2.scalar(select(HumanReview).where(HumanReview.id == rev2_id))
        db_case2 = await verify_s2.scalar(select(RefundCase).where(RefundCase.id == case2_id))

        assert tx2_count == 1
        assert db_order2 is not None and db_order2.refunded_amount_cents == 24000
        assert db_rev2 is not None and db_rev2.authorization_consumed is True
        assert db_case2 is not None and db_case2.status == "HUMAN_RESOLVED"


async def test_concurrent_create_refund_executes_exactly_one_transaction(
    migrated_test_engine: AsyncEngine,
) -> None:
    """Direct create_refund calls sharing one idempotency_key must record 1 DB transaction."""
    session_factory = async_sessionmaker(
        migrated_test_engine, class_=AsyncSession, expire_on_commit=False
    )
    cust, order = await _seed_case_order(session_factory, total_amount_cents=6200)
    case_id = uuid.uuid4()
    idem_key = f"direct-tx-{uuid.uuid4()}"

    async with session_factory() as setup_s:
        case = RefundCase(
            id=case_id,
            case_number=f"CASE-CONC-{uuid.uuid4().hex[:6].upper()}",
            customer_id=cust.id,
            order_id=order.id,
            submitted_order_ref=order.order_number,
            customer_email=cust.email,
            reason_text="Direct tool concurrency idempotency check",
            requested_amount_cents=6200,
            currency="USD",
            status="INVESTIGATING",
            priority="medium",
            langgraph_thread_id=f"thread-{case_id}",
            idempotency_key=f"case-{uuid.uuid4()}",
            is_simulation=True,
        )
        setup_s.add(case)
        await setup_s.flush()
        risk = RiskAssessment(
            case_id=case.id,
            risk_score=10,
            risk_tier="low",
            fraud_score=0.10,
            risk_factors=[],
            gate_decision={"authorized_for_auto_refund": True},
        )
        setup_s.add(risk)
        await setup_s.commit()

    async def _run_once() -> bool:
        async with session_factory() as tx_session:
            out = await create_refund(
                tx_session,
                CreateRefundInput(
                    case_id=case_id,
                    order_id=order.id,
                    amount_cents=6200,
                    currency="USD",
                    authorization_source="deterministic_gate",
                    authorization_ref="gate-v1",
                    idempotency_key=idem_key,
                ),
            )
            await tx_session.commit()
            return out.idempotent_replay

    replays = await asyncio.gather(*[_run_once() for _ in range(4)])
    assert replays.count(False) == 1
    assert replays.count(True) == 3

    async with session_factory() as verify_s:
        tx_count = await verify_s.scalar(
            select(func.count())
            .select_from(RefundTransaction)
            .where(RefundTransaction.idempotency_key == idem_key)
        )
        db_order = await verify_s.scalar(select(Order).where(Order.id == order.id))
        assert tx_count == 1
        assert db_order is not None
        assert db_order.refunded_amount_cents == 6200
