"""Controlled simulated refund execution tool with defense-in-depth validation."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import EntityNotFoundError, RefundAuthorizationError
from app.models.human_review import HumanReview
from app.models.order import Order
from app.models.refund_case import RefundCase
from app.models.refund_transaction import RefundTransaction
from app.models.risk_assessment import RiskAssessment
from app.schemas.tools import CreateRefundInput, CreateRefundOutput
from app.services.audit_service import append_audit_log


async def create_refund(session: AsyncSession, params: CreateRefundInput) -> CreateRefundOutput:
    """Execute an independently authorized simulated refund inside a DB transaction."""
    existing_tx = await session.scalar(
        select(RefundTransaction).where(
            RefundTransaction.idempotency_key == params.idempotency_key
        )
    )
    if existing_tx is not None:
        return CreateRefundOutput(
            transaction_id=existing_tx.id,
            idempotency_key=existing_tx.idempotency_key,
            amount_cents=existing_tx.amount_cents,
            currency=existing_tx.currency,
            status=existing_tx.status,
            idempotent_replay=True,
        )

    case = await session.scalar(
        select(RefundCase).where(RefundCase.id == params.case_id).with_for_update()
    )
    if case is None:
        raise EntityNotFoundError(f"RefundCase {params.case_id} not found.")

    # Re-check idempotency after acquiring the case row lock to prevent concurrent races.
    locked_existing_tx = await session.scalar(
        select(RefundTransaction).where(
            RefundTransaction.idempotency_key == params.idempotency_key
        )
    )
    if locked_existing_tx is not None:
        return CreateRefundOutput(
            transaction_id=locked_existing_tx.id,
            idempotency_key=locked_existing_tx.idempotency_key,
            amount_cents=locked_existing_tx.amount_cents,
            currency=locked_existing_tx.currency,
            status=locked_existing_tx.status,
            idempotent_replay=True,
        )

    order = await session.scalar(
        select(Order).where(Order.id == params.order_id).with_for_update()
    )
    if order is None:
        raise EntityNotFoundError(f"Order {params.order_id} not found.")

    if case.order_id is not None and case.order_id != order.id:
        raise RefundAuthorizationError("Order ID does not match the refund case's order.")

    if order.currency.upper() != params.currency.upper():
        raise RefundAuthorizationError(
            f"Currency mismatch: order is {order.currency}, requested {params.currency}."
        )

    remaining_cents = order.total_amount_cents - order.refunded_amount_cents
    if params.amount_cents > remaining_cents:
        raise RefundAuthorizationError(
            f"Requested refund ({params.amount_cents}) exceeds balance ({remaining_cents})."
        )

    settings = get_settings()
    if params.authorization_source == "deterministic_gate":
        if params.amount_cents > settings.autonomous_refund_cap_cents:
            raise RefundAuthorizationError(
                f"Autonomous refund ({params.amount_cents}) exceeds cap "
                f"({settings.autonomous_refund_cap_cents})."
            )
        latest_risk = await session.scalar(
            select(RiskAssessment)
            .where(RiskAssessment.case_id == case.id)
            .order_by(RiskAssessment.created_at.desc())
            .limit(1)
        )
        if latest_risk is None or not bool(
            latest_risk.gate_decision.get("authorized_for_auto_refund")
        ):
            raise RefundAuthorizationError(
                "No valid deterministic_gate authorization found for this case."
            )
    elif params.authorization_source == "human_review":
        review = await session.scalar(
            select(HumanReview)
            .where(
                HumanReview.case_id == case.id,
                HumanReview.authorization_token == params.authorization_ref,
            )
            .with_for_update()
        )
        if review is None or review.status not in ("approved", "approved_modified"):
            raise RefundAuthorizationError("Valid approved HumanReview authorization not found.")
        if review.authorization_consumed:
            raise RefundAuthorizationError("HumanReview authorization token already consumed.")
        if review.final_approved_amount_cents != params.amount_cents:
            raise RefundAuthorizationError(
                "Refund amount does not match human reviewer's final approved amount."
            )
        review.authorization_consumed = True

    order.refunded_amount_cents += params.amount_cents
    order.status = (
        "refunded"
        if order.refunded_amount_cents >= order.total_amount_cents
        else "partially_refunded"
    )
    case.approved_amount_cents = params.amount_cents
    case.resolved_at = datetime.now(UTC)

    tx = RefundTransaction(
        case_id=case.id,
        order_id=order.id,
        idempotency_key=params.idempotency_key,
        amount_cents=params.amount_cents,
        currency=order.currency,
        authorization_source=params.authorization_source,
        authorization_ref=params.authorization_ref,
        status="completed",
        ledger_snapshot={
            "order_total_cents": order.total_amount_cents,
            "previous_refunded_cents": order.refunded_amount_cents - params.amount_cents,
            "new_refunded_cents": order.refunded_amount_cents,
            "simulated": True,
        },
    )
    session.add(tx)
    await session.flush()

    await append_audit_log(
        session,
        actor_type="system",
        actor_id=params.authorization_source,
        action="refund_executed",
        resource_type="refund_transaction",
        resource_id=str(tx.id),
        case_id=case.id,
        details={
            "order_id": str(order.id),
            "amount_cents": params.amount_cents,
            "currency": order.currency,
            "idempotency_key": params.idempotency_key,
            "authorization_ref": params.authorization_ref,
        },
    )

    return CreateRefundOutput(
        transaction_id=tx.id,
        idempotency_key=tx.idempotency_key,
        amount_cents=tx.amount_cents,
        currency=tx.currency,
        status=tx.status,
        idempotent_replay=False,
    )
