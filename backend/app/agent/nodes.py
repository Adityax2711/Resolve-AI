"""Nine LangGraph workflow nodes for ResolveAI refund investigation."""

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.state import InvestigationState
from app.core.config import get_settings
from app.core.exceptions import LLMProviderError
from app.llm.base import LLMProvider
from app.llm.factory import get_llm_provider
from app.models.refund_case import RefundCase
from app.models.risk_assessment import RiskAssessment
from app.observability.metrics import (
    INVESTIGATION_FAILURES_TOTAL,
    PENDING_REVIEWS_GAUGE,
    REFUND_CASES_TOTAL,
    SIMULATED_REFUNDS_TOTAL,
)
from app.observability.tracing import trace_span
from app.schemas.tools import (
    CreateRefundInput,
    CustomerHistoryInput,
    EscalateCaseInput,
    LookupOrderInput,
    RunFraudCheckInput,
    SearchRefundPolicyInput,
    SendCustomerMessageInput,
)
from app.services.audit_service import append_audit_log
from app.services.authorization_service import AuthorizationInput, evaluate_refund_authorization
from app.services.event_service import publish_case_event
from app.services.risk_service import compute_days_since_delivery
from app.tools import (
    create_refund,
    escalate_case,
    get_customer_history,
    lookup_order,
    run_fraud_check,
    search_refund_policy,
    send_customer_message,
)

logger = logging.getLogger(__name__)


def _get_session_factory(config: RunnableConfig) -> async_sessionmaker[AsyncSession]:
    configurable = config.get("configurable", {})
    factory = configurable.get("session_factory")
    if factory is None:
        raise RuntimeError("session_factory missing from LangGraph configurable context.")
    return factory  # type: ignore[no-any-return]


def _get_provider(config: RunnableConfig) -> LLMProvider:
    configurable = config.get("configurable", {})
    provider = configurable.get("llm_provider")
    if provider is not None:
        return provider  # type: ignore[no-any-return]
    return get_llm_provider()


def _get_redis(config: RunnableConfig) -> Any:
    return config.get("configurable", {}).get("redis_client")


def _append_trace(state: InvestigationState, node_name: str, status: str) -> list[dict[str, Any]]:
    trace = list(state.get("node_trace") or [])
    trace.append(
        {
            "node": node_name,
            "status": status,
            "timestamp": datetime.now(UTC).isoformat(),
        }
    )
    return trace


async def classify_node(state: InvestigationState, config: RunnableConfig) -> dict[str, Any]:
    """NODE 1: Classify customer complaint and extract structured entities."""
    provider = _get_provider(config)
    session_factory = _get_session_factory(config)
    req = state["original_request"]
    case_uuid = uuid.UUID(state["case_id"])

    try:
        with trace_span("workflow.node.classify", {"case_id": state["case_id"]}):
            classification = await provider.run_classify_observed(
                reason_text=str(req.get("reason_text", "")),
                order_ref=req.get("order_ref"),
                requested_amount_cents=req.get("requested_amount_cents"),
                currency=str(req.get("currency", "USD")),
            )
    except LLMProviderError as exc:
        INVESTIGATION_FAILURES_TOTAL.labels(node="classify").inc()
        logger.warning("Classification failed due to LLMProviderError: %s", exc)
        errors = list(state.get("errors") or [])
        errors.append({"node": "classify", "error": str(exc)})
        async with session_factory() as session:
            case = await session.scalar(select(RefundCase).where(RefundCase.id == case_uuid))
            if case is not None:
                case.status = "FAILED_ESCALATED"
                await append_audit_log(
                    session,
                    actor_type="agent",
                    actor_id="classify",
                    action="workflow_node_failed",
                    resource_type="refund_case",
                    resource_id=str(case.id),
                    case_id=case.id,
                    details={"node": "classify", "error": str(exc)},
                )
            await session.commit()
        return {
            "errors": errors,
            "workflow_status": "failed",
            "node_trace": _append_trace(state, "classify", "failed"),
        }

    cls_dict = classification.model_dump(mode="json")
    async with session_factory() as session:
        case = await session.scalar(select(RefundCase).where(RefundCase.id == case_uuid))
        if case is not None:
            case.status = "INVESTIGATING"
            case.category = classification.category
            case.extracted_entities = cls_dict
            if case.requested_amount_cents is None and classification.extracted_amount_cents:
                case.requested_amount_cents = classification.extracted_amount_cents
        await session.commit()

    await publish_case_event(
        case_id=state["case_id"],
        event_type="classification_completed",
        data={"classification": classification.category, "status": "completed"},
        redis_client=_get_redis(config),
    )

    return {
        "classification": cls_dict,
        "workflow_status": "running",
        "node_trace": _append_trace(state, "classify", "ok"),
    }


async def gather_evidence_node(state: InvestigationState, config: RunnableConfig) -> dict[str, Any]:
    """NODE 2: Retrieve order details, customer profile, and prior refund cases."""
    session_factory = _get_session_factory(config)
    req = state["original_request"]
    cls = state.get("classification") or {}
    case_uuid = uuid.UUID(state["case_id"])

    order_ref = req.get("order_ref") or cls.get("extracted_order_ref")
    order_id_val = uuid.UUID(state["order_id"]) if state.get("order_id") else None
    customer_id_val = uuid.UUID(state["customer_id"]) if state.get("customer_id") else None
    customer_email = req.get("customer_email")

    async with session_factory() as session:
        order_out = await lookup_order(
            session,
            LookupOrderInput(
                order_id=order_id_val,
                order_number=order_ref,
                customer_email=customer_email,
            ),
        )
        effective_customer_id = (
            order_out.order.customer_id if order_out.found and order_out.order else customer_id_val
        )
        history_out = await get_customer_history(
            session,
            CustomerHistoryInput(
                customer_id=effective_customer_id,
                customer_email=customer_email,
                exclude_case_id=case_uuid,
            ),
        )

        case = await session.scalar(select(RefundCase).where(RefundCase.id == case_uuid))
        if case is not None:
            if order_out.found and order_out.order:
                case.order_id = order_out.order.id
                case.customer_id = order_out.order.customer_id
            elif history_out.found and history_out.customer:
                case.customer_id = history_out.customer.id
        await session.commit()

    evidence = {
        "order": order_out.order.model_dump(mode="json") if order_out.order else None,
        "order_found": order_out.found,
        "customer": history_out.customer.model_dump(mode="json") if history_out.customer else None,
        "customer_found": history_out.found,
        "prior_cases": [c.model_dump(mode="json") for c in history_out.prior_cases],
        "provenance": {
            "order_source": "postgres.orders",
            "customer_source": "postgres.customers",
            "retrieved_at": datetime.now(UTC).isoformat(),
        },
    }
    await publish_case_event(
        case_id=state["case_id"],
        event_type="evidence_gathered",
        data={"order_found": order_out.found, "status": "completed"},
        redis_client=_get_redis(config),
    )
    return {
        "order_id": str(order_out.order.id) if order_out.order else state.get("order_id"),
        "customer_id": (
            str(history_out.customer.id) if history_out.customer else state.get("customer_id")
        ),
        "gathered_evidence": evidence,
        "node_trace": _append_trace(state, "gather_evidence", "ok"),
    }


async def check_policy_node(state: InvestigationState, config: RunnableConfig) -> dict[str, Any]:
    """NODE 3: Search relevant refund policies and evaluate policy conditions."""
    session_factory = _get_session_factory(config)
    req = state["original_request"]
    cls = state.get("classification") or {}
    evidence = state.get("gathered_evidence") or {}
    order = evidence.get("order")

    category = str(cls.get("category") or "other")
    query_text = str(req.get("reason_text") or category)

    async with session_factory() as session:
        policy_out = await search_refund_policy(
            session,
            SearchRefundPolicyInput(query=query_text, category=category, top_k=3),
        )

    matches = [m.model_dump(mode="json") for m in policy_out.matches]
    within_window: bool | None = None
    auto_eligible: bool | None = None
    days_since_delivery: int | None = None

    if order and order.get("delivered_at"):
        delivered_dt = datetime.fromisoformat(str(order["delivered_at"]))
        days_since_delivery = compute_days_since_delivery(delivered_dt)

    if matches:
        primary_meta = matches[0].get("metadata") or {}
        auto_eligible = bool(primary_meta.get("category_auto_eligible", False))
        max_days = primary_meta.get("max_days")
        grace_days = int(primary_meta.get("grace_days", 0))
        if max_days is not None and days_since_delivery is not None:
            within_window = days_since_delivery <= (int(max_days) + grace_days)
        elif max_days is None:
            within_window = True

    return {
        "policy_results": {
            "retrieval_mode": policy_out.retrieval_mode,
            "matches": matches,
            "within_window": within_window,
            "category_auto_eligible": auto_eligible,
            "days_since_delivery": days_since_delivery,
        },
        "node_trace": _append_trace(state, "check_policy", "ok"),
    }


async def assess_risk_node(state: InvestigationState, config: RunnableConfig) -> dict[str, Any]:
    """NODE 4: Calculate deterministic risk score and persist RiskAssessment."""
    session_factory = _get_session_factory(config)
    evidence = state.get("gathered_evidence") or {}
    cls = state.get("classification") or {}
    req = state["original_request"]
    case_uuid = uuid.UUID(state["case_id"])

    requested_amount = req.get("requested_amount_cents") or cls.get("extracted_amount_cents")
    requested_currency = req.get("currency") or cls.get("extracted_currency") or "USD"

    fraud_out = await run_fraud_check(
        RunFraudCheckInput(
            order=evidence.get("order"),
            customer=evidence.get("customer"),
            prior_cases=evidence.get("prior_cases") or [],
            requested_amount_cents=requested_amount,
            requested_currency=requested_currency,
            category=str(cls.get("category") or "other"),
        )
    )
    assessment_dict = fraud_out.assessment.model_dump(mode="json")

    async with session_factory() as session:
        record = RiskAssessment(
            case_id=case_uuid,
            risk_score=fraud_out.assessment.risk_score,
            risk_tier=fraud_out.assessment.risk_tier,
            fraud_score=fraud_out.assessment.fraud_score,
            risk_factors=assessment_dict["factors"],
            gate_decision={},
        )
        session.add(record)
        await session.commit()
        assessment_dict["record_id"] = str(record.id)

    await publish_case_event(
        case_id=state["case_id"],
        event_type="risk_assessed",
        data={
            "risk_level": fraud_out.assessment.risk_tier,
            "risk_score": fraud_out.assessment.risk_score,
        },
        redis_client=_get_redis(config),
    )

    return {
        "risk_assessment": assessment_dict,
        "node_trace": _append_trace(state, "assess_risk", "ok"),
    }


async def recommend_node(state: InvestigationState, config: RunnableConfig) -> dict[str, Any]:
    """NODE 5: Generate advisory AI recommendation (never financial authorization)."""
    provider = _get_provider(config)
    session_factory = _get_session_factory(config)
    case_uuid = uuid.UUID(state["case_id"])

    try:
        with trace_span("workflow.node.recommend", {"case_id": state["case_id"]}):
            rec = await provider.run_recommend_observed(
                classification=state.get("classification") or {},
                evidence=state.get("gathered_evidence") or {},
                policy_results=state.get("policy_results") or {},
                risk_assessment=state.get("risk_assessment") or {},
            )
    except LLMProviderError as exc:
        INVESTIGATION_FAILURES_TOTAL.labels(node="recommend").inc()
        logger.warning("Recommendation failed due to LLMProviderError: %s", exc)
        errors = list(state.get("errors") or [])
        errors.append({"node": "recommend", "error": str(exc)})
        async with session_factory() as session:
            case = await session.scalar(select(RefundCase).where(RefundCase.id == case_uuid))
            if case is not None:
                case.status = "FAILED_ESCALATED"
                await append_audit_log(
                    session,
                    actor_type="agent",
                    actor_id="recommend",
                    action="workflow_node_failed",
                    resource_type="refund_case",
                    resource_id=str(case.id),
                    case_id=case.id,
                    details={"node": "recommend", "error": str(exc)},
                )
            await session.commit()
        return {
            "errors": errors,
            "workflow_status": "failed",
            "node_trace": _append_trace(state, "recommend", "failed"),
        }

    rec_dict = rec.model_dump(mode="json")
    async with session_factory() as session:
        case = await session.scalar(select(RefundCase).where(RefundCase.id == case_uuid))
        if case is not None:
            case.ai_recommendation = rec_dict
        await session.commit()

    return {
        "recommendation": rec_dict,
        "node_trace": _append_trace(state, "recommend", "ok"),
    }


async def decision_gate_node(state: InvestigationState, config: RunnableConfig) -> dict[str, Any]:
    """NODE 6: Run deterministic Python authorization rules independent of LLM."""
    session_factory = _get_session_factory(config)
    settings = get_settings()
    evidence = state.get("gathered_evidence") or {}
    policy = state.get("policy_results") or {}
    risk = state.get("risk_assessment") or {}
    cls = state.get("classification") or {}
    req = state["original_request"]

    order = evidence.get("order")
    customer = evidence.get("customer")

    requested_amount = req.get("requested_amount_cents") or cls.get("extracted_amount_cents")
    requested_currency = req.get("currency") or cls.get("extracted_currency")

    auth_input = AuthorizationInput(
        order_found=bool(evidence.get("order_found")),
        order_status=order.get("status") if order else None,
        order_total_amount_cents=order.get("total_amount_cents") if order else None,
        order_refunded_amount_cents=order.get("refunded_amount_cents", 0) if order else 0,
        order_currency=order.get("currency") if order else None,
        requested_amount_cents=requested_amount,
        requested_currency=requested_currency,
        customer_found=bool(evidence.get("customer_found")),
        customer_tier=customer.get("tier") if customer else None,
        category=str(cls.get("category") or "other"),
        policy_within_window=policy.get("within_window"),
        policy_auto_eligible=policy.get("category_auto_eligible"),
        risk_score=int(risk.get("risk_score", 100)),
        risk_tier=str(risk.get("risk_tier", "critical")),
        autonomous_refund_cap_cents=settings.autonomous_refund_cap_cents,
        max_auto_risk_score=settings.risk_auto_approve_max_score,
    )
    decision = evaluate_refund_authorization(auth_input)
    decision_dict = decision.model_dump(mode="json")
    decision_dict["authorization_source"] = "deterministic_gate"
    decision_dict["authorization_ref"] = f"gate-{state['case_id']}"

    risk_record_id = risk.get("record_id")
    if risk_record_id:
        async with session_factory() as session:
            rec = await session.scalar(
                select(RiskAssessment).where(RiskAssessment.id == uuid.UUID(risk_record_id))
            )
            if rec is not None:
                rec.gate_decision = decision_dict
            await session.commit()

    return {
        "authorization_result": decision_dict,
        "node_trace": _append_trace(state, "decision_gate", "ok"),
    }


async def execute_refund_node(state: InvestigationState, config: RunnableConfig) -> dict[str, Any]:
    """NODE 7: Execute authorized simulated refund via controlled create_refund tool."""
    session_factory = _get_session_factory(config)
    auth = state.get("authorization_result") or {}
    evidence = state.get("gathered_evidence") or {}
    order = evidence.get("order")
    case_uuid = uuid.UUID(state["case_id"])

    auth_source = str(auth.get("authorization_source") or "deterministic_gate")
    is_authorized = (
        auth.get("authorized_for_auto_refund") is True
        or auth.get("decision") == "HUMAN_APPROVED"
    )
    if not is_authorized or not order:
        return {
            "workflow_status": "failed",
            "errors": list(state.get("errors") or [])
            + [{"node": "execute_refund", "error": "Unauthorized refund execution attempt."}],
            "node_trace": _append_trace(state, "execute_refund", "blocked"),
        }

    amount_cents = int(auth["approved_amount_cents"])
    currency = str(auth["currency"])
    auth_ref = str(auth["authorization_ref"])
    idempotency_key = f"refund-{state['case_id']}-{auth_source}"

    async with session_factory() as session:
        with trace_span("workflow.node.execute_refund", {"case_id": state["case_id"]}):
            tx_out = await create_refund(
                session,
                CreateRefundInput(
                    case_id=case_uuid,
                    order_id=uuid.UUID(str(order["id"])),
                    amount_cents=amount_cents,
                    currency=currency,
                    idempotency_key=idempotency_key,
                    authorization_source=auth_source,  # type: ignore[arg-type]
                    authorization_ref=auth_ref,
                ),
            )
        case = await session.scalar(select(RefundCase).where(RefundCase.id == case_uuid))
        if case is not None:
            case.status = (
                "HUMAN_RESOLVED" if auth_source == "human_review" else "AUTO_RESOLVED"
            )
        await session.commit()

    if not tx_out.idempotent_replay:
        SIMULATED_REFUNDS_TOTAL.labels(
            currency=currency,
            authorization_source=auth_source,
        ).inc()

    await publish_case_event(
        case_id=state["case_id"],
        event_type="refund_executed",
        data={
            "status": "completed",
            "amount_cents": amount_cents,
            "currency": currency,
        },
        redis_client=_get_redis(config),
    )

    return {
        "refund_result": tx_out.model_dump(mode="json"),
        "node_trace": _append_trace(state, "execute_refund", "ok"),
    }


async def queue_for_human_node(state: InvestigationState, config: RunnableConfig) -> dict[str, Any]:
    """NODE 8: Escalate case for human review and pause at PostgreSQL checkpoint."""
    session_factory = _get_session_factory(config)
    auth = state.get("authorization_result") or {}
    rec = state.get("recommendation") or {}
    case_uuid = uuid.UUID(state["case_id"])
    reason = "; ".join(auth.get("reasons") or ["Escalated by deterministic decision gate."])

    async with session_factory() as session:
        escalation = await escalate_case(
            session,
            EscalateCaseInput(
                case_id=case_uuid,
                escalation_reason=reason,
                ai_recommended_action=rec.get("action"),
                ai_recommended_amount_cents=rec.get("suggested_amount_cents"),
            ),
        )
        case = await session.scalar(select(RefundCase).where(RefundCase.id == case_uuid))
        if case is not None and case.status != "PENDING_HUMAN":
            case.status = "PENDING_HUMAN"
        await session.commit()

    if not escalation.duplicate_prevented:
        PENDING_REVIEWS_GAUGE.inc()

    await publish_case_event(
        case_id=state["case_id"],
        event_type="human_review_required",
        data={"status": "pending_review", "review_id": str(escalation.review_id)},
        redis_client=_get_redis(config),
    )

    resume_payload: dict[str, Any] = interrupt(
        {
            "case_id": state["case_id"],
            "review_id": str(escalation.review_id),
            "escalation_reason": reason,
        }
    )

    decision = str(resume_payload.get("decision", "rejected"))
    if decision in ("approved", "approved_modified"):
        new_auth = {
            "decision": "HUMAN_APPROVED",
            "authorized_for_auto_refund": False,
            "requires_human_review": False,
            "approved_amount_cents": int(resume_payload["approved_amount_cents"]),
            "currency": str(resume_payload.get("currency", "USD")),
            "authorization_source": "human_review",
            "authorization_ref": str(resume_payload["authorization_token"]),
            "reasons": [f"Human reviewer decision: {decision}"],
        }
    else:
        new_auth = {
            "decision": "REJECT",
            "authorized_for_auto_refund": False,
            "requires_human_review": False,
            "approved_amount_cents": 0,
            "currency": str(auth.get("currency", "USD")),
            "authorization_source": "human_review",
            "authorization_ref": str(resume_payload.get("review_id", escalation.review_id)),
            "reasons": [f"Human reviewer rejected request: {resume_payload.get('notes', '')}"],
        }

    return {
        "human_review_status": resume_payload,
        "authorization_result": new_auth,
        "workflow_status": "running",
        "node_trace": _append_trace(state, "queue_for_human", f"resumed:{decision}"),
    }


async def notify_customer_node(state: InvestigationState, config: RunnableConfig) -> dict[str, Any]:
    """NODE 9: Record and synthetically deliver customer notification idempotently."""
    session_factory = _get_session_factory(config)
    req = state["original_request"]
    refund_res = state.get("refund_result")
    auth = state.get("authorization_result") or {}
    case_uuid = uuid.UUID(state["case_id"])
    recipient_email = str(req.get("customer_email") or "customer@example.com")

    if refund_res and refund_res.get("status") == "completed":
        outcome = "approved"
        template = "refund_approved"
        subject = f"Refund Approved for Case {req.get('case_number', state['case_id'])}"
        body = (
            f"Your refund of {refund_res['amount_cents']} {refund_res['currency']} (minor units) "
            f"has been processed. Transaction ID: {refund_res['transaction_id']}."
        )
    else:
        outcome = "rejected"
        template = "refund_rejected"
        subject = f"Refund Request Update for Case {req.get('case_number', state['case_id'])}"
        reasons = "; ".join(auth.get("reasons") or ["Request did not meet refund policy criteria."])
        body = f"Your refund request could not be approved. Reason: {reasons}"

    idempotency_key = f"notify-{state['case_id']}-{outcome}"

    async with session_factory() as session:
        if outcome == "rejected":
            case = await session.scalar(select(RefundCase).where(RefundCase.id == case_uuid))
            if case is not None and case.status not in ("AUTO_RESOLVED", "HUMAN_RESOLVED"):
                case.status = "REJECTED"
                case.resolved_at = datetime.now(UTC)

        msg_out = await send_customer_message(
            session,
            SendCustomerMessageInput(
                case_id=case_uuid,
                recipient_email=recipient_email,
                template_name=template,
                subject=subject,
                body=body,
                idempotency_key=idempotency_key,
            ),
        )
        await session.commit()

    await publish_case_event(
        case_id=state["case_id"],
        event_type="investigation_completed",
        data={"status": "completed", "outcome": outcome},
        redis_client=_get_redis(config),
    )
    category = str((state.get("classification") or {}).get("category") or "other")
    REFUND_CASES_TOTAL.labels(category=category, outcome=outcome).inc()

    return {
        "notification_status": msg_out.model_dump(mode="json"),
        "workflow_status": "completed",
        "node_trace": _append_trace(state, "notify_customer", "ok"),
    }
