"""LangGraph 9-node investigation workflow definition and conditional routing."""

from typing import Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agent.nodes import (
    assess_risk_node,
    check_policy_node,
    classify_node,
    decision_gate_node,
    execute_refund_node,
    gather_evidence_node,
    notify_customer_node,
    queue_for_human_node,
    recommend_node,
)
from app.agent.state import InvestigationState


def _route_after_classify(state: InvestigationState) -> Literal["gather_evidence", "__end__"]:
    if state.get("workflow_status") == "failed" or state.get("errors"):
        return "__end__"
    return "gather_evidence"


def _route_after_recommend(state: InvestigationState) -> Literal["decision_gate", "__end__"]:
    if state.get("workflow_status") == "failed" or state.get("errors"):
        return "__end__"
    return "decision_gate"


def _route_after_decision_gate(
    state: InvestigationState,
) -> Literal["execute_refund", "queue_for_human", "notify_customer"]:
    auth = state.get("authorization_result") or {}
    decision = auth.get("decision")
    if decision == "AUTO_APPROVE" and auth.get("authorized_for_auto_refund") is True:
        return "execute_refund"
    if decision == "ESCALATE_HUMAN":
        return "queue_for_human"
    return "notify_customer"


def _route_after_human_review(
    state: InvestigationState,
) -> Literal["execute_refund", "notify_customer"]:
    auth = state.get("authorization_result") or {}
    if auth.get("decision") == "HUMAN_APPROVED":
        return "execute_refund"
    return "notify_customer"


def build_investigation_graph(
    checkpointer: BaseCheckpointSaver | None = None,
) -> CompiledStateGraph:
    """Build and compile the 9-node ResolveAI refund investigation LangGraph."""
    builder = StateGraph(InvestigationState)

    builder.add_node("classify", classify_node)
    builder.add_node("gather_evidence", gather_evidence_node)
    builder.add_node("check_policy", check_policy_node)
    builder.add_node("assess_risk", assess_risk_node)
    builder.add_node("recommend", recommend_node)
    builder.add_node("decision_gate", decision_gate_node)
    builder.add_node("execute_refund", execute_refund_node)
    builder.add_node("queue_for_human", queue_for_human_node)
    builder.add_node("notify_customer", notify_customer_node)

    builder.add_edge(START, "classify")
    builder.add_conditional_edges(
        "classify",
        _route_after_classify,
        {"gather_evidence": "gather_evidence", "__end__": END},
    )
    builder.add_edge("gather_evidence", "check_policy")
    builder.add_edge("check_policy", "assess_risk")
    builder.add_edge("assess_risk", "recommend")
    builder.add_conditional_edges(
        "recommend",
        _route_after_recommend,
        {"decision_gate": "decision_gate", "__end__": END},
    )
    builder.add_conditional_edges(
        "decision_gate",
        _route_after_decision_gate,
        {
            "execute_refund": "execute_refund",
            "queue_for_human": "queue_for_human",
            "notify_customer": "notify_customer",
        },
    )
    builder.add_conditional_edges(
        "queue_for_human",
        _route_after_human_review,
        {
            "execute_refund": "execute_refund",
            "notify_customer": "notify_customer",
        },
    )
    builder.add_edge("execute_refund", "notify_customer")
    builder.add_edge("notify_customer", END)

    return builder.compile(checkpointer=checkpointer)
