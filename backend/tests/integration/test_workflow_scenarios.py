"""End-to-end integration tests for all 10 required ResolveAI Phase 2 scenarios."""

import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.exceptions import LLMProviderError
from app.llm.base import ClassificationOutput, LLMProvider, RecommendationOutput
from app.models.audit_log import AuditLog
from app.models.customer import Customer
from app.models.customer_message import CustomerMessage
from app.models.human_review import HumanReview
from app.models.order import Order
from app.models.refund_transaction import RefundTransaction
from app.models.risk_assessment import RiskAssessment
from app.models.user import User
from app.schemas.refund import HumanReviewDecisionRequest, InvestigateRefundRequest
from app.services.investigation_service import (
    retry_investigation,
    start_investigation,
    submit_human_review_decision,
)


class _UnavailableLLMProvider(LLMProvider):
    provider_name = "unavailable_test"

    async def classify_complaint(self, **kwargs: object) -> ClassificationOutput:
        raise LLMProviderError("Simulated upstream LLM outage")

    async def generate_recommendation(self, **kwargs: object) -> RecommendationOutput:
        raise LLMProviderError("Simulated upstream LLM outage")


def _session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)


async def _create_synthetic_customer_and_order(
    session: AsyncSession,
    *,
    tier: str = "standard",
    account_age_days: int = 300,
    order_status: str = "delivered",
    total_amount_cents: int = 4500,
    refunded_amount_cents: int = 0,
    days_ago_delivered: int = 5,
    currency: str = "USD",
) -> tuple[Customer, Order]:
    uid = uuid.uuid4().hex[:8].upper()
    cust = Customer(
        external_id=f"CUST-T-{uid}",
        email=f"test-{uid.lower()}@example.com",
        full_name=f"Test User {uid}",
        tier=tier,
        account_age_days=account_age_days,
        lifetime_orders_count=5,
        lifetime_spend_cents=50000,
    )
    session.add(cust)
    await session.flush()

    now = datetime.now(UTC)
    order = Order(
        order_number=f"ORD-T-{uid}",
        customer_id=cust.id,
        status=order_status,
        total_amount_cents=total_amount_cents,
        refunded_amount_cents=refunded_amount_cents,
        currency=currency,
        items=[
            {
                "sku": "TEST-1",
                "name": "Test Item",
                "qty": 1,
                "unit_price_cents": total_amount_cents,
            }
        ],
        ordered_at=now - timedelta(days=days_ago_delivered + 3),
        delivered_at=now - timedelta(days=days_ago_delivered),
    )
    session.add(order)
    await session.commit()
    return cust, order


async def test_scenario_1_eligible_damaged_product_auto_refund(
    db_session: AsyncSession,
    migrated_test_engine: AsyncEngine,
    client: AsyncClient,
) -> None:
    cust, order = await _create_synthetic_customer_and_order(
        db_session, total_amount_cents=4500, days_ago_delivered=5
    )
    factory = _session_factory(migrated_test_engine)
    from tests.conftest import _get_test_db_url

    case, run, is_replay = await start_investigation(
        factory,
        request=InvestigateRefundRequest(
            customer_email=cust.email,
            order_ref=order.order_number,
            reason_text="Item arrived damaged and cracked.",
            requested_amount_cents=4500,
            currency="USD",
        ),
        actor_id="test-analyst",
        database_url=_get_test_db_url(),
    )
    assert is_replay is False
    assert case.status == "AUTO_RESOLVED"
    assert case.approved_amount_cents == 4500
    assert run.status == "completed"
    assert run.step_count >= 7

    tx_count = await db_session.scalar(
        select(func.count(RefundTransaction.id)).where(RefundTransaction.case_id == case.id)
    )
    msg_count = await db_session.scalar(
        select(func.count(CustomerMessage.id)).where(CustomerMessage.case_id == case.id)
    )
    assert tx_count == 1
    assert msg_count == 1


async def test_scenario_2_outside_policy_window_rejected(
    db_session: AsyncSession,
    migrated_test_engine: AsyncEngine,
) -> None:
    cust, order = await _create_synthetic_customer_and_order(
        db_session, total_amount_cents=4500, days_ago_delivered=45
    )
    factory = _session_factory(migrated_test_engine)
    from tests.conftest import _get_test_db_url

    case, run, _ = await start_investigation(
        factory,
        request=InvestigateRefundRequest(
            customer_email=cust.email,
            order_ref=order.order_number,
            reason_text="Item arrived damaged.",
            requested_amount_cents=4500,
        ),
        actor_id="test-analyst",
        database_url=_get_test_db_url(),
    )
    assert case.status == "REJECTED"
    assert run.status == "completed"
    tx_count = await db_session.scalar(
        select(func.count(RefundTransaction.id)).where(RefundTransaction.case_id == case.id)
    )
    assert tx_count == 0


async def test_scenario_3_already_refunded_order_rejected(
    db_session: AsyncSession,
    migrated_test_engine: AsyncEngine,
) -> None:
    cust, order = await _create_synthetic_customer_and_order(
        db_session,
        order_status="refunded",
        total_amount_cents=4500,
        refunded_amount_cents=4500,
    )
    factory = _session_factory(migrated_test_engine)
    from tests.conftest import _get_test_db_url

    case, run, _ = await start_investigation(
        factory,
        request=InvestigateRefundRequest(
            customer_email=cust.email,
            order_ref=order.order_number,
            reason_text="Item arrived damaged.",
            requested_amount_cents=4500,
        ),
        actor_id="test-analyst",
        database_url=_get_test_db_url(),
    )
    assert case.status == "REJECTED"
    tx_count = await db_session.scalar(
        select(func.count(RefundTransaction.id)).where(RefundTransaction.case_id == case.id)
    )
    assert tx_count == 0


async def test_scenario_4_missing_order_escalates_safely(
    db_session: AsyncSession,
    migrated_test_engine: AsyncEngine,
) -> None:
    factory = _session_factory(migrated_test_engine)
    from tests.conftest import _get_test_db_url

    case, run, _ = await start_investigation(
        factory,
        request=InvestigateRefundRequest(
            customer_email="unknown-person@example.com",
            order_ref="ORD-DOES-NOT-EXIST",
            reason_text="My package is damaged.",
            requested_amount_cents=3000,
        ),
        actor_id="test-analyst",
        database_url=_get_test_db_url(),
    )
    assert case.status == "PENDING_HUMAN"
    assert run.status == "interrupted"
    review_count = await db_session.scalar(
        select(func.count(HumanReview.id)).where(HumanReview.case_id == case.id)
    )
    tx_count = await db_session.scalar(
        select(func.count(RefundTransaction.id)).where(RefundTransaction.case_id == case.id)
    )
    assert review_count == 1
    assert tx_count == 0


async def test_scenario_5_high_risk_customer_escalated(
    db_session: AsyncSession,
    migrated_test_engine: AsyncEngine,
) -> None:
    cust, order = await _create_synthetic_customer_and_order(
        db_session, tier="flagged", account_age_days=5, total_amount_cents=5000
    )
    factory = _session_factory(migrated_test_engine)
    from tests.conftest import _get_test_db_url

    case, run, _ = await start_investigation(
        factory,
        request=InvestigateRefundRequest(
            customer_email=cust.email,
            order_ref=order.order_number,
            reason_text="Item arrived damaged.",
            requested_amount_cents=5000,
        ),
        actor_id="test-analyst",
        database_url=_get_test_db_url(),
    )
    assert case.status == "PENDING_HUMAN"
    assert run.status == "interrupted"
    risk = await db_session.scalar(
        select(RiskAssessment).where(RiskAssessment.case_id == case.id)
    )
    assert risk is not None and risk.risk_score >= 45


async def test_scenario_6_amount_exceeds_auto_cap_escalated(
    db_session: AsyncSession,
    migrated_test_engine: AsyncEngine,
) -> None:
    cust, order = await _create_synthetic_customer_and_order(
        db_session, total_amount_cents=25000
    )
    factory = _session_factory(migrated_test_engine)
    from tests.conftest import _get_test_db_url

    case, run, _ = await start_investigation(
        factory,
        request=InvestigateRefundRequest(
            customer_email=cust.email,
            order_ref=order.order_number,
            reason_text="Item arrived damaged.",
            requested_amount_cents=25000,
        ),
        actor_id="test-analyst",
        database_url=_get_test_db_url(),
    )
    assert case.status == "PENDING_HUMAN"
    assert run.status == "interrupted"
    tx_count = await db_session.scalar(
        select(func.count(RefundTransaction.id)).where(RefundTransaction.case_id == case.id)
    )
    assert tx_count == 0


async def test_scenario_7_and_10_human_review_resume_across_restart(
    db_session: AsyncSession,
    migrated_test_engine: AsyncEngine,
) -> None:
    """Covers Scenario 7 (HITL approval) & Scenario 10 (resume from Postgres checkpoint)."""
    cust, order = await _create_synthetic_customer_and_order(
        db_session, total_amount_cents=22000
    )
    factory = _session_factory(migrated_test_engine)
    from tests.conftest import _get_test_db_url

    db_url = _get_test_db_url()
    case, run, _ = await start_investigation(
        factory,
        request=InvestigateRefundRequest(
            customer_email=cust.email,
            order_ref=order.order_number,
            reason_text="Item arrived damaged.",
            requested_amount_cents=22000,
        ),
        actor_id="test-analyst",
        database_url=db_url,
    )
    assert case.status == "PENDING_HUMAN"
    assert run.status == "interrupted"

    reviewer = await db_session.scalar(select(User).where(User.email == "reviewer@resolveai.dev"))
    assert reviewer is not None

    # Resuming opens a brand-new AsyncPostgresSaver & compiled graph (simulating backend restart)
    resumed_case, review, resumed_run = await submit_human_review_decision(
        factory,
        case_id=case.id,
        reviewer=reviewer,
        decision_req=HumanReviewDecisionRequest(
            decision="approved",
            approved_amount_cents=22000,
            operator_notes="Verified photo evidence.",
        ),
        database_url=db_url,
    )
    assert resumed_case.status == "HUMAN_RESOLVED"
    assert resumed_case.approved_amount_cents == 22000
    assert review.status == "approved"
    assert review.authorization_consumed is True
    assert resumed_run.status == "completed"

    tx_count = await db_session.scalar(
        select(func.count(RefundTransaction.id)).where(RefundTransaction.case_id == case.id)
    )
    review_count = await db_session.scalar(
        select(func.count(HumanReview.id)).where(HumanReview.case_id == case.id)
    )
    assert tx_count == 1
    assert review_count == 1


async def test_scenario_8_duplicate_workflow_idempotency(
    db_session: AsyncSession,
    migrated_test_engine: AsyncEngine,
) -> None:
    cust, order = await _create_synthetic_customer_and_order(
        db_session, total_amount_cents=4000
    )
    factory = _session_factory(migrated_test_engine)
    from tests.conftest import _get_test_db_url

    db_url = _get_test_db_url()
    idem_key = f"idem-case-{uuid.uuid4()}"
    req = InvestigateRefundRequest(
        customer_email=cust.email,
        order_ref=order.order_number,
        reason_text="Item arrived damaged.",
        requested_amount_cents=4000,
        idempotency_key=idem_key,
    )
    case1, _, replay1 = await start_investigation(
        factory, request=req, actor_id="test", database_url=db_url
    )
    case2, _, replay2 = await start_investigation(
        factory, request=req, actor_id="test", database_url=db_url
    )
    assert replay1 is False
    assert replay2 is True
    assert case1.id == case2.id

    tx_count = await db_session.scalar(
        select(func.count(RefundTransaction.id)).where(RefundTransaction.case_id == case1.id)
    )
    assert tx_count == 1


async def test_scenario_9_llm_unavailable_fails_safely_and_retries(
    db_session: AsyncSession,
    migrated_test_engine: AsyncEngine,
) -> None:
    cust, order = await _create_synthetic_customer_and_order(
        db_session, total_amount_cents=4000
    )
    factory = _session_factory(migrated_test_engine)
    from tests.conftest import _get_test_db_url

    db_url = _get_test_db_url()
    case, run, _ = await start_investigation(
        factory,
        request=InvestigateRefundRequest(
            customer_email=cust.email,
            order_ref=order.order_number,
            reason_text="Item arrived damaged.",
            requested_amount_cents=4000,
        ),
        actor_id="test",
        database_url=db_url,
        llm_provider=_UnavailableLLMProvider(),
    )
    assert case.status == "FAILED_ESCALATED"
    assert run.status == "failed"
    tx_count = await db_session.scalar(
        select(func.count(RefundTransaction.id)).where(RefundTransaction.case_id == case.id)
    )
    assert tx_count == 0

    retried_case, retried_run = await retry_investigation(
        factory,
        case_id=case.id,
        actor_id="test",
        database_url=db_url,
    )
    assert retried_case.status == "AUTO_RESOLVED"
    assert retried_run.status == "completed"
    assert retried_run.retry_count == 1

    audit_count = await db_session.scalar(
        select(func.count(AuditLog.event_id)).where(AuditLog.case_id == case.id)
    )
    assert audit_count is not None and audit_count >= 2
