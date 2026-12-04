"""Orchestration service for running, retrying, and resuming refund investigations."""

import hashlib
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from langchain_core.runnables import RunnableConfig
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.checkpointer import open_postgres_checkpointer
from app.agent.graph import build_investigation_graph
from app.agent.state import InvestigationState
from app.core.exceptions import EntityNotFoundError, WorkflowTransitionError
from app.llm.base import LLMProvider
from app.llm.factory import get_llm_provider
from app.models.agent_run import AgentRun
from app.models.human_review import HumanReview
from app.models.refund_case import RefundCase
from app.models.user import User
from app.observability.langfuse import get_langfuse_tracker
from app.observability.metrics import (
    INVESTIGATION_DURATION_SECONDS,
    INVESTIGATION_RUNS_TOTAL,
)
from app.observability.tracing import trace_span
from app.schemas.refund import HumanReviewDecisionRequest, InvestigateRefundRequest
from app.services.audit_service import append_audit_log
from app.services.event_service import publish_case_event
from app.services.review_service import (
    ACTIVE_REVIEW_STATUSES,
    approve_review,
    reject_review,
)


def _generate_case_number() -> str:
    return f"CASE-{uuid.uuid4().hex[:10].upper()}"


async def _sync_agent_run_after_invoke(
    session: AsyncSession,
    *,
    run: AgentRun,
    result_state: dict[str, Any],
) -> str:
    """Update AgentRun telemetry from LangGraph execution result and return workflow_status."""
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


async def start_investigation(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    request: InvestigateRefundRequest,
    actor_id: str,
    database_url: str | None = None,
    llm_provider: LLMProvider | None = None,
    redis_client: Any = None,
) -> tuple[RefundCase, AgentRun, bool]:
    """Create a RefundCase (idempotently) and execute the 9-node LangGraph workflow."""
    async with session_factory() as session:
        if request.idempotency_key:
            lock_digest = hashlib.sha256(request.idempotency_key.encode("utf-8")).digest()[:8]
            lock_key = int.from_bytes(lock_digest, "big", signed=True)
            await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})

            existing_case = await session.scalar(
                select(RefundCase).where(RefundCase.idempotency_key == request.idempotency_key)
            )
            if existing_case is not None:
                latest_run = await session.scalar(
                    select(AgentRun)
                    .where(AgentRun.case_id == existing_case.id)
                    .order_by(AgentRun.started_at.desc())
                    .limit(1)
                )
                assert latest_run is not None
                return existing_case, latest_run, True

        case_id = uuid.uuid4()
        thread_id = f"thread-{case_id}"
        case = RefundCase(
            id=case_id,
            case_number=_generate_case_number(),
            submitted_order_ref=request.order_ref,
            customer_email=str(request.customer_email).lower(),
            reason_text=request.reason_text,
            requested_amount_cents=request.requested_amount_cents,
            currency=request.currency.upper(),
            status="NEW",
            priority=request.priority,
            langgraph_thread_id=thread_id,
            idempotency_key=request.idempotency_key,
            is_simulation=request.is_simulation,
        )
        session.add(case)
        await session.flush()

        run = AgentRun(
            case_id=case.id,
            thread_id=thread_id,
            status="running",
            step_count=0,
            retry_count=0,
            node_trace=[],
        )
        session.add(run)

        await append_audit_log(
            session,
            actor_type="human",
            actor_id=actor_id,
            action="investigation_started",
            resource_type="refund_case",
            resource_id=str(case.id),
            case_id=case.id,
            details={"case_number": case.case_number, "thread_id": thread_id},
        )
        await session.commit()
        await session.refresh(case)
        await session.refresh(run)

    initial_state: InvestigationState = {
        "case_id": str(case.id),
        "customer_id": None,
        "order_id": None,
        "original_request": {
            "case_number": case.case_number,
            "customer_email": case.customer_email,
            "order_ref": case.submitted_order_ref,
            "reason_text": case.reason_text,
            "requested_amount_cents": case.requested_amount_cents,
            "currency": case.currency,
        },
        "errors": [],
        "workflow_status": "running",
        "node_trace": [],
    }

    await publish_case_event(
        case_id=case.id,
        event_type="investigation_started",
        data={"status": "started", "case_number": case.case_number},
        redis_client=redis_client,
    )

    provider = llm_provider or get_llm_provider()
    config: RunnableConfig = {
        "configurable": {
            "thread_id": case.langgraph_thread_id,
            "session_factory": session_factory,
            "llm_provider": provider,
            "redis_client": redis_client,
        }
    }

    tracker = get_langfuse_tracker()
    inv_start = time.perf_counter()
    with (
        trace_span(
            "workflow.investigation",
            {"case_id": str(case.id), "thread_id": case.langgraph_thread_id},
        ),
        tracker.observe_investigation(
            case_id=str(case.id),
            run_id=str(run.id),
            thread_id=case.langgraph_thread_id,
        ),
    ):
        async with open_postgres_checkpointer(database_url) as checkpointer:
            graph = build_investigation_graph(checkpointer=checkpointer)
            result_state = await graph.ainvoke(initial_state, config=config)

    async with session_factory() as session:
        db_case = await session.scalar(select(RefundCase).where(RefundCase.id == case.id))
        db_run = await session.scalar(select(AgentRun).where(AgentRun.id == run.id))
        assert db_case is not None and db_run is not None
        wf_status = await _sync_agent_run_after_invoke(
            session, run=db_run, result_state=result_state
        )
        await session.commit()
        await session.refresh(db_case)
        await session.refresh(db_run)
        INVESTIGATION_RUNS_TOTAL.labels(status=wf_status).inc()
        INVESTIGATION_DURATION_SECONDS.labels(status=wf_status).observe(
            time.perf_counter() - inv_start
        )
        return db_case, db_run, False


async def retry_investigation(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    case_id: uuid.UUID,
    actor_id: str,
    database_url: str | None = None,
    llm_provider: LLMProvider | None = None,
    redis_client: Any = None,
) -> tuple[RefundCase, AgentRun]:
    """Safely retry a failed investigation workflow."""
    async with session_factory() as session:
        case = await session.scalar(select(RefundCase).where(RefundCase.id == case_id))
        if case is None:
            raise EntityNotFoundError(f"RefundCase {case_id} not found.")
        if case.status != "FAILED_ESCALATED":
            raise WorkflowTransitionError(
                f"Only FAILED_ESCALATED cases can be retried (current status: {case.status})."
            )

        prev_run = await session.scalar(
            select(AgentRun)
            .where(AgentRun.case_id == case.id)
            .order_by(AgentRun.started_at.desc())
            .limit(1)
        )
        next_retry = (prev_run.retry_count + 1) if prev_run else 1
        new_thread_id = f"thread-{case.id}-retry-{next_retry}"
        case.langgraph_thread_id = new_thread_id
        case.status = "INVESTIGATING"

        run = AgentRun(
            case_id=case.id,
            thread_id=new_thread_id,
            status="running",
            step_count=0,
            retry_count=next_retry,
            node_trace=[],
        )
        session.add(run)
        await append_audit_log(
            session,
            actor_type="human",
            actor_id=actor_id,
            action="investigation_retried",
            resource_type="refund_case",
            resource_id=str(case.id),
            case_id=case.id,
            details={"retry_count": next_retry, "thread_id": new_thread_id},
        )
        await session.commit()
        await session.refresh(case)
        await session.refresh(run)

    initial_state: InvestigationState = {
        "case_id": str(case.id),
        "customer_id": str(case.customer_id) if case.customer_id else None,
        "order_id": str(case.order_id) if case.order_id else None,
        "original_request": {
            "case_number": case.case_number,
            "customer_email": case.customer_email,
            "order_ref": case.submitted_order_ref,
            "reason_text": case.reason_text,
            "requested_amount_cents": case.requested_amount_cents,
            "currency": case.currency,
        },
        "errors": [],
        "workflow_status": "running",
        "node_trace": [],
    }

    await publish_case_event(
        case_id=case.id,
        event_type="investigation_started",
        data={"status": "started", "case_number": case.case_number},
        redis_client=redis_client,
    )

    provider = llm_provider or get_llm_provider()
    config: RunnableConfig = {
        "configurable": {
            "thread_id": case.langgraph_thread_id,
            "session_factory": session_factory,
            "llm_provider": provider,
            "redis_client": redis_client,
        }
    }

    async with open_postgres_checkpointer(database_url) as checkpointer:
        graph = build_investigation_graph(checkpointer=checkpointer)
        result_state = await graph.ainvoke(initial_state, config=config)

    async with session_factory() as session:
        db_case = await session.scalar(select(RefundCase).where(RefundCase.id == case.id))
        db_run = await session.scalar(select(AgentRun).where(AgentRun.id == run.id))
        assert db_case is not None and db_run is not None
        await _sync_agent_run_after_invoke(session, run=db_run, result_state=result_state)
        await session.commit()
        await session.refresh(db_case)
        await session.refresh(db_run)
        return db_case, db_run


async def submit_human_review_decision(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    case_id: uuid.UUID,
    reviewer: User,
    decision_req: HumanReviewDecisionRequest,
    database_url: str | None = None,
    llm_provider: LLMProvider | None = None,
) -> tuple[RefundCase, HumanReview, AgentRun]:
    """Delegate case-level review decision to review_service without duplicating logic."""
    async with session_factory() as session:
        case = await session.scalar(select(RefundCase).where(RefundCase.id == case_id))
        if case is None:
            raise EntityNotFoundError(f"RefundCase {case_id} not found.")
        review = await session.scalar(
            select(HumanReview)
            .where(HumanReview.case_id == case.id, HumanReview.status.in_(ACTIVE_REVIEW_STATUSES))
            .order_by(HumanReview.created_at.desc())
            .limit(1)
        )
        if review is None:
            raise EntityNotFoundError(f"Active HumanReview not found for case {case_id}.")
        review_id = review.id

    reason = decision_req.operator_notes.strip() or f"Reviewer decision: {decision_req.decision}"
    if decision_req.decision in ("approved", "approved_modified"):
        await approve_review(
            session_factory,
            review_id=review_id,
            reviewer=reviewer,
            approved_amount_cents=decision_req.approved_amount_cents,
            reason=reason,
            operator_notes=decision_req.operator_notes,
            database_url=database_url,
            llm_provider=llm_provider,
        )
    else:
        await reject_review(
            session_factory,
            review_id=review_id,
            reviewer=reviewer,
            reason=reason,
            operator_notes=decision_req.operator_notes,
            database_url=database_url,
            llm_provider=llm_provider,
        )

    async with session_factory() as session:
        db_case = await session.scalar(select(RefundCase).where(RefundCase.id == case_id))
        db_review = await session.scalar(select(HumanReview).where(HumanReview.id == review_id))
        db_run = await session.scalar(
            select(AgentRun)
            .where(AgentRun.case_id == case_id)
            .order_by(AgentRun.started_at.desc())
            .limit(1)
        )
        assert db_case is not None and db_review is not None and db_run is not None
        return db_case, db_review, db_run
