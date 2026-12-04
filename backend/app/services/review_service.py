"""Complete human-in-the-loop review lifecycle service with concurrency & safety guards."""

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.types import Command
from sqlalchemy import asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.checkpointer import open_postgres_checkpointer
from app.agent.graph import build_investigation_graph
from app.core.config import get_settings
from app.core.exceptions import (
    AuthorizationError,
    EntityNotFoundError,
    RefundAuthorizationError,
    WorkflowTransitionError,
)
from app.llm.base import LLMProvider
from app.llm.factory import get_llm_provider
from app.models.agent_run import AgentRun
from app.models.audit_log import AuditLog
from app.models.customer import Customer
from app.models.human_review import HumanReview
from app.models.order import Order
from app.models.refund_case import RefundCase
from app.models.refund_transaction import RefundTransaction
from app.models.review_event import ReviewEvent
from app.models.risk_assessment import RiskAssessment
from app.models.user import User
from app.observability.metrics import (
    PENDING_REVIEWS_GAUGE,
    REFUND_FAILURES_TOTAL,
    REVIEW_DECISIONS_TOTAL,
    REVIEW_DURATION_SECONDS,
)
from app.schemas.review import (
    ReviewActionResponse,
    ReviewDetailResponse,
    ReviewEventDTO,
    ReviewQueueItem,
    ReviewQueueResponse,
)
from app.schemas.tools import SendCustomerMessageInput
from app.services.audit_service import append_audit_log
from app.services.authorization_service import (
    HumanReviewAuthorizationInput,
    evaluate_human_review_authorization,
)
from app.services.policy_service import search_policies_hybrid
from app.services.risk_service import compute_days_since_delivery
from app.tools.notification_tools import send_customer_message

ACTIVE_REVIEW_STATUSES = ("pending", "in_review", "more_info_requested", "escalated")
TERMINAL_REVIEW_STATUSES = ("approved", "approved_modified", "rejected")

PRIORITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def _check_optimistic_version(review: HumanReview, expected_version: int | None) -> None:
    if expected_version is not None and review.version != expected_version:
        raise WorkflowTransitionError(
            f"Concurrent modification detected: expected version {expected_version}, "
            f"actual {review.version}."
        )


def _sync_run_telemetry(run: AgentRun, result_state: dict[str, Any]) -> str:
    trace = list(result_state.get("node_trace") or [])
    run.node_trace = trace
    run.step_count = len(trace)
    if "__interrupt__" in result_state:
        run.status = "interrupted"
        return "interrupted"
    if result_state.get("workflow_status") == "failed" or result_state.get("errors"):
        errors = result_state.get("errors") or []
        run.status = "failed"
        run.error_message = str(errors[-1].get("error")) if errors else "Workflow failed."
        run.completed_at = datetime.now(UTC)
        return "failed"
    run.status = "completed"
    run.completed_at = datetime.now(UTC)
    return "completed"


_CASE_RESUME_LOCKS: dict[uuid.UUID, asyncio.Lock] = {}


def _get_case_resume_lock(case_id: uuid.UUID) -> asyncio.Lock:
    lock = _CASE_RESUME_LOCKS.get(case_id)
    if lock is None:
        lock = asyncio.Lock()
        _CASE_RESUME_LOCKS[case_id] = lock
    return lock


async def _resume_graph_after_review(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    case_id: uuid.UUID,
    thread_id: str,
    reviewer_id: uuid.UUID,
    resume_payload: dict[str, Any],
    database_url: str | None = None,
    llm_provider: LLMProvider | None = None,
) -> tuple[RefundCase, AgentRun]:
    """Resume the paused LangGraph checkpoint and record resumption in audit logs."""
    async with _get_case_resume_lock(case_id):
        async with session_factory() as session:
            existing_case = await session.scalar(
                select(RefundCase).where(RefundCase.id == case_id)
            )
            existing_run = await session.scalar(
                select(AgentRun)
                .where(AgentRun.case_id == case_id)
                .order_by(AgentRun.started_at.desc())
                .limit(1)
            )
            if (
                existing_case is not None
                and existing_run is not None
                and existing_case.status in ("HUMAN_RESOLVED", "REJECTED")
                and existing_run.status == "completed"
            ):
                return existing_case, existing_run

        provider = llm_provider or get_llm_provider()
        config: RunnableConfig = {
            "configurable": {
                "thread_id": thread_id,
                "session_factory": session_factory,
                "llm_provider": provider,
            }
        }
        async with open_postgres_checkpointer(database_url) as checkpointer:
            graph = build_investigation_graph(checkpointer=checkpointer)
            result_state = await graph.ainvoke(Command(resume=resume_payload), config=config)

        async with session_factory() as session:
            case = await session.scalar(select(RefundCase).where(RefundCase.id == case_id))
            run = await session.scalar(
                select(AgentRun)
                .where(AgentRun.case_id == case_id)
                .order_by(AgentRun.started_at.desc())
                .limit(1)
            )
            if case is None or run is None:
                raise EntityNotFoundError(
                    f"Case or AgentRun missing after resume for {case_id}."
                )

            wf_status = _sync_run_telemetry(run, result_state)
            await append_audit_log(
                session,
                actor_type="human",
                actor_id=str(reviewer_id),
                action="WORKFLOW_RESUMED",
                resource_type="agent_run",
                resource_id=str(run.id),
                case_id=case.id,
                details={
                    "thread_id": thread_id,
                    "decision": resume_payload.get("decision"),
                    "workflow_status": wf_status,
                    "case_status": case.status,
                },
            )
            await session.commit()
            await session.refresh(case)
            await session.refresh(run)
            return case, run


async def list_reviews(
    session: AsyncSession,
    *,
    status_filter: str | None = None,
    risk_tier: str | None = None,
    assigned_to: uuid.UUID | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    limit: int = 25,
    offset: int = 0,
) -> ReviewQueueResponse:
    """Query human reviews using SQL pagination, filtering, and sorting."""
    ranked_risk_sq = (
        select(
            RiskAssessment.case_id.label("case_id"),
            RiskAssessment.risk_score.label("risk_score"),
            RiskAssessment.risk_tier.label("risk_tier"),
            func.row_number()
            .over(
                partition_by=RiskAssessment.case_id,
                order_by=RiskAssessment.created_at.desc(),
            )
            .label("rn"),
        )
        .subquery()
    )
    latest_risk_sq = (
        select(
            ranked_risk_sq.c.case_id,
            ranked_risk_sq.c.risk_score,
            ranked_risk_sq.c.risk_tier,
        )
        .where(ranked_risk_sq.c.rn == 1)
        .subquery()
    )

    base_stmt = (
        select(
            HumanReview,
            RefundCase,
            latest_risk_sq.c.risk_score,
            latest_risk_sq.c.risk_tier,
        )
        .join(RefundCase, HumanReview.case_id == RefundCase.id)
        .outerjoin(latest_risk_sq, latest_risk_sq.c.case_id == RefundCase.id)
    )

    if status_filter:
        base_stmt = base_stmt.where(HumanReview.status == status_filter)
    if risk_tier:
        base_stmt = base_stmt.where(latest_risk_sq.c.risk_tier == risk_tier)
    if assigned_to is not None:
        base_stmt = base_stmt.where(HumanReview.assigned_to == assigned_to)
    if created_from is not None:
        base_stmt = base_stmt.where(HumanReview.created_at >= created_from)
    if created_to is not None:
        base_stmt = base_stmt.where(HumanReview.created_at <= created_to)

    count_stmt = select(func.count()).select_from(base_stmt.subquery())
    total = int((await session.scalar(count_stmt)) or 0)

    order_fn = asc if sort_dir.lower() == "asc" else desc
    if sort_by == "priority":
        from sqlalchemy import case as sql_case

        priority_rank = sql_case(
            (RefundCase.priority == "critical", 0),
            (RefundCase.priority == "high", 1),
            (RefundCase.priority == "medium", 2),
            else_=3,
        )
        base_stmt = base_stmt.order_by(order_fn(priority_rank), desc(HumanReview.created_at))
    else:
        base_stmt = base_stmt.order_by(order_fn(HumanReview.created_at))

    rows = (await session.execute(base_stmt.limit(limit).offset(offset))).all()
    items = [
        ReviewQueueItem(
            review_id=review.id,
            case_id=case.id,
            case_number=case.case_number,
            case_status=case.status,
            priority=case.priority,
            category=case.category,
            requested_amount_cents=case.requested_amount_cents,
            currency=case.currency,
            review_status=review.status,
            escalation_reason=review.escalation_reason,
            escalated_to_role=review.escalated_to_role,
            assigned_to=review.assigned_to,
            risk_score=r_score,
            risk_tier=r_tier,
            ai_recommended_action=review.ai_recommended_action,
            version=review.version,
            created_at=review.created_at,
        )
        for review, case, r_score, r_tier in rows
    ]
    return ReviewQueueResponse(items=items, total=total, limit=limit, offset=offset)


async def get_review_detail(
    session: AsyncSession,
    *,
    review_id: uuid.UUID,
    viewer: User,
) -> ReviewDetailResponse:
    """Return full inspection context for a human review, separating AI vs deterministic gate."""
    review = await session.scalar(select(HumanReview).where(HumanReview.id == review_id))
    if review is None:
        raise EntityNotFoundError(f"HumanReview {review_id} not found.")

    case = await session.scalar(select(RefundCase).where(RefundCase.id == review.case_id))
    if case is None:
        raise EntityNotFoundError(f"RefundCase {review.case_id} not found.")

    customer = (
        await session.scalar(select(Customer).where(Customer.id == case.customer_id))
        if case.customer_id
        else None
    )
    order = (
        await session.scalar(select(Order).where(Order.id == case.order_id))
        if case.order_id
        else None
    )
    latest_risk = await session.scalar(
        select(RiskAssessment)
        .where(RiskAssessment.case_id == case.id)
        .order_by(RiskAssessment.created_at.desc())
        .limit(1)
    )
    events = (
        await session.execute(
            select(ReviewEvent)
            .where(ReviewEvent.review_id == review.id)
            .order_by(ReviewEvent.created_at.asc())
        )
    ).scalars().all()
    txs = (
        await session.execute(
            select(RefundTransaction)
            .where(RefundTransaction.case_id == case.id)
            .order_by(RefundTransaction.created_at.asc())
        )
    ).scalars().all()
    audits = (
        await session.execute(
            select(AuditLog)
            .where(AuditLog.case_id == case.id)
            .order_by(AuditLog.seq_id.asc())
        )
    ).scalars().all()

    _, policy_matches = await search_policies_hybrid(
        session,
        query=case.reason_text,
        category=case.category,
        top_k=3,
    )

    # Role-based customer data exposure: mask email for standard reviewer unless senior/admin
    customer_dict: dict[str, Any] | None = None
    if customer is not None:
        customer_dict = {
            "id": str(customer.id),
            "external_id": customer.external_id,
            "tier": customer.tier,
            "account_age_days": customer.account_age_days,
            "lifetime_orders_count": customer.lifetime_orders_count,
            "lifetime_spend_cents": customer.lifetime_spend_cents,
        }
        if viewer.role in ("senior_reviewer", "admin"):
            customer_dict["full_name"] = customer.full_name
            customer_dict["email"] = customer.email

    order_dict: dict[str, Any] | None = None
    if order is not None:
        order_dict = {
            "id": str(order.id),
            "order_number": order.order_number,
            "status": order.status,
            "total_amount_cents": order.total_amount_cents,
            "refunded_amount_cents": order.refunded_amount_cents,
            "remaining_refundable_cents": order.total_amount_cents - order.refunded_amount_cents,
            "currency": order.currency,
            "items": order.items,
            "ordered_at": order.ordered_at.isoformat(),
            "delivered_at": order.delivered_at.isoformat() if order.delivered_at else None,
        }

    return ReviewDetailResponse(
        review_id=review.id,
        review_status=review.status,
        escalation_reason=review.escalation_reason,
        escalated_to_role=review.escalated_to_role,
        assigned_to=review.assigned_to,
        decided_by=review.decided_by,
        decision_reason=review.decision_reason,
        operator_notes=review.operator_notes,
        final_approved_amount_cents=review.final_approved_amount_cents,
        authorization_consumed=review.authorization_consumed,
        version=review.version,
        created_at=review.created_at,
        decided_at=review.decided_at,
        case={
            "id": str(case.id),
            "case_number": case.case_number,
            "status": case.status,
            "priority": case.priority,
            "category": case.category,
            "reason_text": case.reason_text,
            "requested_amount_cents": case.requested_amount_cents,
            "approved_amount_cents": case.approved_amount_cents,
            "currency": case.currency,
            "created_at": case.created_at.isoformat(),
        },
        customer=customer_dict,
        order=order_dict,
        ai_classification=case.extracted_entities,
        ai_recommendation=case.ai_recommendation,
        policy_evidence=[
            {
                "slug": p.slug,
                "title": p.title,
                "version": p.version,
                "category": p.category,
                "passage": passage,
                "score": score,
            }
            for p, score, passage in policy_matches
        ],
        risk_assessment=(
            {
                "risk_score": latest_risk.risk_score,
                "risk_tier": latest_risk.risk_tier,
                "fraud_score": latest_risk.fraud_score,
                "risk_factors": latest_risk.risk_factors,
            }
            if latest_risk
            else None
        ),
        deterministic_authorization_decision=(
            latest_risk.gate_decision if latest_risk else None
        ),
        review_events=[ReviewEventDTO.model_validate(e) for e in events],
        transactions=[
            {
                "id": str(t.id),
                "amount_cents": t.amount_cents,
                "currency": t.currency,
                "authorization_source": t.authorization_source,
                "status": t.status,
                "created_at": t.created_at.isoformat(),
            }
            for t in txs
        ],
        audit_history=[
            {
                "event_id": str(a.event_id),
                "actor_type": a.actor_type,
                "actor_id": a.actor_id,
                "action": a.action,
                "resource_type": a.resource_type,
                "created_at": a.created_at.isoformat(),
            }
            for a in audits
        ],
    )


async def assign_review(
    session: AsyncSession,
    *,
    review_id: uuid.UUID,
    actor: User,
    assignee_id: uuid.UUID | None,
    reason: str,
    expected_version: int | None = None,
) -> ReviewActionResponse:
    """Assign or claim a human review under row-level locking."""
    target_assignee = assignee_id or actor.id
    assignee = await session.scalar(
        select(User).where(User.id == target_assignee, User.is_active.is_(True))
    )
    if assignee is None or assignee.role not in ("reviewer", "senior_reviewer", "admin"):
        raise AuthorizationError("Target assignee must be an active reviewer or admin.")

    review = await session.scalar(
        select(HumanReview).where(HumanReview.id == review_id).with_for_update()
    )
    if review is None:
        raise EntityNotFoundError(f"HumanReview {review_id} not found.")
    _check_optimistic_version(review, expected_version)

    if review.status not in ACTIVE_REVIEW_STATUSES:
        raise WorkflowTransitionError(
            f"Cannot assign review in terminal status '{review.status}'."
        )

    case = await session.scalar(
        select(RefundCase).where(RefundCase.id == review.case_id).with_for_update()
    )
    if case is None:
        raise EntityNotFoundError(f"RefundCase {review.case_id} not found.")

    prev_status = review.status
    new_status = "in_review" if review.status == "pending" else review.status
    review.assigned_to = assignee.id
    review.assigned_at = datetime.now(UTC)
    review.status = new_status
    review.version += 1
    case.assigned_to = assignee.id

    session.add(
        ReviewEvent(
            review_id=review.id,
            case_id=case.id,
            actor_id=actor.id,
            action="REVIEW_ASSIGNED",
            previous_status=prev_status,
            new_status=new_status,
            reason=reason,
            notes=f"Assigned to {assignee.id}",
        )
    )
    await append_audit_log(
        session,
        actor_type="human",
        actor_id=str(actor.id),
        action="REVIEW_ASSIGNED",
        resource_type="human_review",
        resource_id=str(review.id),
        case_id=case.id,
        details={"assignee_id": str(assignee.id), "reason": reason},
    )
    await session.commit()

    return ReviewActionResponse(
        review_id=review.id,
        case_id=case.id,
        review_status=review.status,
        case_status=case.status,
        workflow_status="interrupted",
        version=review.version,
    )


async def approve_review(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    review_id: uuid.UUID,
    reviewer: User,
    approved_amount_cents: int | None,
    reason: str,
    operator_notes: str = "",
    expected_version: int | None = None,
    database_url: str | None = None,
    llm_provider: LLMProvider | None = None,
) -> ReviewActionResponse:
    """Revalidate deterministic authorization, record approval, and resume LangGraph."""
    settings = get_settings()
    needs_resume = True
    resume_payload: dict[str, Any] = {}
    thread_id = ""
    case_id_val: uuid.UUID

    async with session_factory() as session:
        review = await session.scalar(
            select(HumanReview).where(HumanReview.id == review_id).with_for_update()
        )
        if review is None:
            raise EntityNotFoundError(f"HumanReview {review_id} not found.")
        _check_optimistic_version(review, expected_version)

        case = await session.scalar(
            select(RefundCase).where(RefundCase.id == review.case_id).with_for_update()
        )
        if case is None:
            raise EntityNotFoundError(f"RefundCase {review.case_id} not found.")

        case_id_val = case.id
        thread_id = case.langgraph_thread_id

        # Idempotent replay or crash-recovery check
        if review.status in ("approved", "approved_modified"):
            requested = approved_amount_cents or review.final_approved_amount_cents
            if requested != review.final_approved_amount_cents:
                raise WorkflowTransitionError(
                    "Review already approved with a different amount."
                )
            if review.authorization_consumed and case.status == "HUMAN_RESOLVED":
                return ReviewActionResponse(
                    review_id=review.id,
                    case_id=case.id,
                    review_status=review.status,
                    case_status=case.status,
                    workflow_status="completed",
                    version=review.version,
                    idempotent_replay=True,
                    final_approved_amount_cents=review.final_approved_amount_cents,
                )
            # Recovery path: approved in DB, checkpoint not yet consumed
            resume_payload = {
                "review_id": str(review.id),
                "decision": review.status,
                "approved_amount_cents": review.final_approved_amount_cents,
                "currency": case.currency,
                "authorization_token": review.authorization_token,
                "notes": review.operator_notes or operator_notes,
            }
            needs_resume = True
        elif review.status == "rejected":
            raise WorkflowTransitionError("Review has already been rejected.")
        elif review.status not in ACTIVE_REVIEW_STATUSES:
            raise WorkflowTransitionError(f"Invalid review status '{review.status}'.")
        else:
            if case.status not in ("PENDING_HUMAN", "MORE_INFO_REQUIRED"):
                raise WorkflowTransitionError(
                    f"Case {case.id} is not awaiting review (status={case.status})."
                )

            order = (
                await session.scalar(
                    select(Order).where(Order.id == case.order_id).with_for_update()
                )
                if case.order_id
                else None
            )
            latest_risk = await session.scalar(
                select(RiskAssessment)
                .where(RiskAssessment.case_id == case.id)
                .order_by(RiskAssessment.created_at.desc())
                .limit(1)
            )
            risk_tier = latest_risk.risk_tier if latest_risk else "medium"
            order_remaining = (
                (order.total_amount_cents - order.refunded_amount_cents) if order else 0
            )
            target_amount = (
                approved_amount_cents
                if approved_amount_cents is not None
                else (case.requested_amount_cents or order_remaining)
            )
            if target_amount <= 0:
                raise RefundAuthorizationError("Approved amount must be greater than zero.")

            # Determine policy window deterministically
            policy_within_window: bool | None = None
            if order and order.delivered_at:
                _, policy_matches = await search_policies_hybrid(
                    session, query=case.reason_text, category=case.category, top_k=1
                )
                if policy_matches:
                    meta = policy_matches[0][0].policy_metadata or {}
                    max_days = meta.get("max_days")
                    grace_days = int(meta.get("grace_days", 0))
                    days_since = compute_days_since_delivery(order.delivered_at)
                    if max_days is not None and days_since is not None:
                        policy_within_window = days_since <= (int(max_days) + grace_days)

            auth_check = evaluate_human_review_authorization(
                HumanReviewAuthorizationInput(
                    order_found=order is not None,
                    order_status=order.status if order else None,
                    order_total_amount_cents=order.total_amount_cents if order else None,
                    order_refunded_amount_cents=order.refunded_amount_cents if order else 0,
                    order_currency=order.currency if order else None,
                    approved_amount_cents=target_amount,
                    requested_currency=case.currency,
                    policy_within_window=policy_within_window,
                    risk_tier=risk_tier,
                    review_status=review.status,
                    reviewer_role=reviewer.role,
                    reviewer_refund_cap_cents=settings.reviewer_refund_cap_cents,
                )
            )

            if not auth_check.authorized:
                session.add(
                    ReviewEvent(
                        review_id=review.id,
                        case_id=case.id,
                        actor_id=reviewer.id,
                        action="REVIEW_APPROVAL_BLOCKED",
                        previous_status=review.status,
                        new_status=review.status,
                        reason="; ".join(auth_check.reasons),
                        notes=operator_notes,
                    )
                )
                await append_audit_log(
                    session,
                    actor_type="human",
                    actor_id=str(reviewer.id),
                    action="REVIEW_APPROVAL_BLOCKED",
                    resource_type="human_review",
                    resource_id=str(review.id),
                    case_id=case.id,
                    details={
                        "reasons": auth_check.reasons,
                        "requires_senior_escalation": auth_check.requires_senior_escalation,
                    },
                )
                await session.commit()
                REFUND_FAILURES_TOTAL.labels(reason="review_revalidation_blocked").inc()
                if auth_check.requires_senior_escalation:
                    raise AuthorizationError("; ".join(auth_check.reasons))
                raise RefundAuthorizationError("; ".join(auth_check.reasons))

            prev_status = review.status
            default_requested = case.requested_amount_cents or order_remaining
            new_status = "approved_modified" if target_amount != default_requested else "approved"
            auth_token = f"hr-{uuid.uuid4()}"

            review.status = new_status
            review.decided_by = reviewer.id
            review.final_approved_amount_cents = target_amount
            review.decision_reason = reason
            review.operator_notes = operator_notes
            review.authorization_token = auth_token
            review.decided_at = datetime.now(UTC)
            review.version += 1

            session.add(
                ReviewEvent(
                    review_id=review.id,
                    case_id=case.id,
                    actor_id=reviewer.id,
                    action="REVIEW_APPROVED",
                    previous_status=prev_status,
                    new_status=new_status,
                    reason=reason,
                    notes=operator_notes,
                )
            )
            await append_audit_log(
                session,
                actor_type="human",
                actor_id=str(reviewer.id),
                action=f"human_review_{new_status}",
                resource_type="human_review",
                resource_id=str(review.id),
                case_id=case.id,
                details={
                    "approved_amount_cents": target_amount,
                    "currency": auth_check.currency,
                    "reviewer_role": reviewer.role,
                    "reason": reason,
                },
            )
            await session.commit()
            await session.refresh(review)

            REVIEW_DECISIONS_TOTAL.labels(
                decision=new_status,
                reviewer_role=reviewer.role,
            ).inc()
            PENDING_REVIEWS_GAUGE.dec()
            if review.decided_at and review.created_at:
                created_utc = (
                    review.created_at.replace(tzinfo=UTC)
                    if review.created_at.tzinfo is None
                    else review.created_at
                )
                REVIEW_DURATION_SECONDS.labels(decision=new_status).observe(
                    max(0.0, (review.decided_at - created_utc).total_seconds())
                )

            resume_payload = {
                "review_id": str(review.id),
                "decision": new_status,
                "approved_amount_cents": target_amount,
                "currency": auth_check.currency,
                "authorization_token": auth_token,
                "notes": operator_notes,
            }

    if needs_resume:
        updated_case, updated_run = await _resume_graph_after_review(
            session_factory,
            case_id=case_id_val,
            thread_id=thread_id,
            reviewer_id=reviewer.id,
            resume_payload=resume_payload,
            database_url=database_url,
            llm_provider=llm_provider,
        )
        return ReviewActionResponse(
            review_id=review_id,
            case_id=updated_case.id,
            review_status=review.status,
            case_status=updated_case.status,
            workflow_status=updated_run.status,
            version=review.version,
            final_approved_amount_cents=review.final_approved_amount_cents,
        )

    raise WorkflowTransitionError("Unexpected review state.")


async def reject_review(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    review_id: uuid.UUID,
    reviewer: User,
    reason: str,
    operator_notes: str = "",
    expected_version: int | None = None,
    database_url: str | None = None,
    llm_provider: LLMProvider | None = None,
) -> ReviewActionResponse:
    """Reject a refund review under row locks and resume LangGraph to notify customer."""
    async with session_factory() as session:
        review = await session.scalar(
            select(HumanReview).where(HumanReview.id == review_id).with_for_update()
        )
        if review is None:
            raise EntityNotFoundError(f"HumanReview {review_id} not found.")
        _check_optimistic_version(review, expected_version)

        case = await session.scalar(
            select(RefundCase).where(RefundCase.id == review.case_id).with_for_update()
        )
        if case is None:
            raise EntityNotFoundError(f"RefundCase {review.case_id} not found.")

        if review.status == "rejected" and case.status == "REJECTED":
            return ReviewActionResponse(
                review_id=review.id,
                case_id=case.id,
                review_status=review.status,
                case_status=case.status,
                workflow_status="completed",
                version=review.version,
                idempotent_replay=True,
                final_approved_amount_cents=0,
            )

        if review.status in ("approved", "approved_modified"):
            raise WorkflowTransitionError("Review has already been approved.")

        if review.status == "escalated" and reviewer.role not in ("senior_reviewer", "admin"):
            raise AuthorizationError("Senior reviewer or admin required to decide escalated case.")

        if review.status not in ACTIVE_REVIEW_STATUSES and review.status != "rejected":
            raise WorkflowTransitionError(f"Invalid review status '{review.status}'.")

        if review.status != "rejected":
            prev_status = review.status
            review.status = "rejected"
            review.decided_by = reviewer.id
            review.final_approved_amount_cents = 0
            review.decision_reason = reason
            review.operator_notes = operator_notes
            review.decided_at = datetime.now(UTC)
            review.version += 1

            session.add(
                ReviewEvent(
                    review_id=review.id,
                    case_id=case.id,
                    actor_id=reviewer.id,
                    action="REVIEW_REJECTED",
                    previous_status=prev_status,
                    new_status="rejected",
                    reason=reason,
                    notes=operator_notes,
                )
            )
            await append_audit_log(
                session,
                actor_type="human",
                actor_id=str(reviewer.id),
                action="human_review_rejected",
                resource_type="human_review",
                resource_id=str(review.id),
                case_id=case.id,
                details={"reason": reason, "reviewer_role": reviewer.role},
            )
            await session.commit()
            await session.refresh(review)

            REVIEW_DECISIONS_TOTAL.labels(
                decision="rejected",
                reviewer_role=reviewer.role,
            ).inc()
            PENDING_REVIEWS_GAUGE.dec()
            if review.decided_at and review.created_at:
                created_utc = (
                    review.created_at.replace(tzinfo=UTC)
                    if review.created_at.tzinfo is None
                    else review.created_at
                )
                REVIEW_DURATION_SECONDS.labels(decision="rejected").observe(
                    max(0.0, (review.decided_at - created_utc).total_seconds())
                )

        case_id_val = case.id
        thread_id = case.langgraph_thread_id
        review_version = review.version

    updated_case, updated_run = await _resume_graph_after_review(
        session_factory,
        case_id=case_id_val,
        thread_id=thread_id,
        reviewer_id=reviewer.id,
        resume_payload={
            "review_id": str(review_id),
            "decision": "rejected",
            "approved_amount_cents": 0,
            "currency": case.currency,
            "notes": f"{reason}. {operator_notes}".strip(),
        },
        database_url=database_url,
        llm_provider=llm_provider,
    )
    return ReviewActionResponse(
        review_id=review_id,
        case_id=updated_case.id,
        review_status="rejected",
        case_status=updated_case.status,
        workflow_status=updated_run.status,
        version=review_version,
        final_approved_amount_cents=0,
    )


async def request_more_information(
    session: AsyncSession,
    *,
    review_id: uuid.UUID,
    reviewer: User,
    reason: str,
    customer_prompt: str,
    expected_version: int | None = None,
) -> ReviewActionResponse:
    """Pause review awaiting customer info without authorizing funds or resuming refund."""
    review = await session.scalar(
        select(HumanReview).where(HumanReview.id == review_id).with_for_update()
    )
    if review is None:
        raise EntityNotFoundError(f"HumanReview {review_id} not found.")
    _check_optimistic_version(review, expected_version)

    if review.status not in ACTIVE_REVIEW_STATUSES:
        raise WorkflowTransitionError(
            f"Cannot request information for review in status '{review.status}'."
        )

    case = await session.scalar(
        select(RefundCase).where(RefundCase.id == review.case_id).with_for_update()
    )
    if case is None:
        raise EntityNotFoundError(f"RefundCase {review.case_id} not found.")

    prev_status = review.status
    review.status = "more_info_requested"
    review.decision_reason = reason
    review.version += 1
    case.status = "MORE_INFO_REQUIRED"

    await send_customer_message(
        session,
        SendCustomerMessageInput(
            case_id=case.id,
            recipient_email=case.customer_email,
            template_name="more_info_requested",
            subject=f"Additional Information Needed for Case {case.case_number}",
            body=customer_prompt,
            idempotency_key=f"more-info-{case.id}-v{review.version}",
        ),
    )

    session.add(
        ReviewEvent(
            review_id=review.id,
            case_id=case.id,
            actor_id=reviewer.id,
            action="REVIEW_MORE_INFO_REQUESTED",
            previous_status=prev_status,
            new_status="more_info_requested",
            reason=reason,
            notes=customer_prompt,
        )
    )
    await append_audit_log(
        session,
        actor_type="human",
        actor_id=str(reviewer.id),
        action="REVIEW_MORE_INFO_REQUESTED",
        resource_type="human_review",
        resource_id=str(review.id),
        case_id=case.id,
        details={"reason": reason},
    )
    await session.commit()

    return ReviewActionResponse(
        review_id=review.id,
        case_id=case.id,
        review_status=review.status,
        case_status=case.status,
        workflow_status="interrupted",
        version=review.version,
    )


async def escalate_review(
    session: AsyncSession,
    *,
    review_id: uuid.UUID,
    reviewer: User,
    reason: str,
    target_role: str = "senior_reviewer",
    expected_version: int | None = None,
) -> ReviewActionResponse:
    """Escalate an active review to senior_reviewer or admin."""
    review = await session.scalar(
        select(HumanReview).where(HumanReview.id == review_id).with_for_update()
    )
    if review is None:
        raise EntityNotFoundError(f"HumanReview {review_id} not found.")
    _check_optimistic_version(review, expected_version)

    if review.status not in ACTIVE_REVIEW_STATUSES:
        raise WorkflowTransitionError(
            f"Cannot escalate review in terminal status '{review.status}'."
        )

    case = await session.scalar(
        select(RefundCase).where(RefundCase.id == review.case_id).with_for_update()
    )
    if case is None:
        raise EntityNotFoundError(f"RefundCase {review.case_id} not found.")

    prev_status = review.status
    review.status = "escalated"
    review.escalated_to_role = target_role
    review.escalation_reason = f"{review.escalation_reason} | Escalated: {reason}"
    review.assigned_to = None
    review.version += 1

    session.add(
        ReviewEvent(
            review_id=review.id,
            case_id=case.id,
            actor_id=reviewer.id,
            action="REVIEW_ESCALATED",
            previous_status=prev_status,
            new_status="escalated",
            reason=reason,
            notes=f"Escalated to {target_role}",
        )
    )
    await append_audit_log(
        session,
        actor_type="human",
        actor_id=str(reviewer.id),
        action="REVIEW_ESCALATED",
        resource_type="human_review",
        resource_id=str(review.id),
        case_id=case.id,
        details={"target_role": target_role, "reason": reason},
    )
    await session.commit()

    return ReviewActionResponse(
        review_id=review.id,
        case_id=case.id,
        review_status=review.status,
        case_status=case.status,
        workflow_status="interrupted",
        version=review.version,
    )
