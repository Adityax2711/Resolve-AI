"""Controlled order and customer history lookup tools."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Customer
from app.models.order import Order
from app.models.refund_case import RefundCase
from app.schemas.tools import (
    CustomerHistoryInput,
    CustomerHistoryOutput,
    CustomerProfileDTO,
    LookupOrderInput,
    LookupOrderOutput,
    OrderRecordDTO,
    PriorCaseSummaryDTO,
)


async def lookup_order(session: AsyncSession, params: LookupOrderInput) -> LookupOrderOutput:
    """Retrieve structured order details by order_id or order_number."""
    stmt = select(Order)
    if params.order_id is not None:
        stmt = stmt.where(Order.id == params.order_id)
    elif params.order_number:
        stmt = stmt.where(Order.order_number == params.order_number.strip().upper())
    else:
        return LookupOrderOutput(found=False, message="No order_id or order_number provided.")

    order = await session.scalar(stmt)
    if order is None:
        return LookupOrderOutput(found=False, message="Order not found.")

    remaining = max(0, order.total_amount_cents - order.refunded_amount_cents)
    return LookupOrderOutput(
        found=True,
        order=OrderRecordDTO(
            id=order.id,
            order_number=order.order_number,
            customer_id=order.customer_id,
            status=order.status,
            total_amount_cents=order.total_amount_cents,
            refunded_amount_cents=order.refunded_amount_cents,
            remaining_refundable_cents=remaining,
            currency=order.currency,
            items=list(order.items or []),
            ordered_at=order.ordered_at,
            delivered_at=order.delivered_at,
        ),
        message="Order located.",
    )


async def get_customer_history(
    session: AsyncSession,
    params: CustomerHistoryInput,
) -> CustomerHistoryOutput:
    """Retrieve customer profile and prior refund cases."""
    customer: Customer | None = None
    if params.customer_id is not None:
        customer = await session.scalar(select(Customer).where(Customer.id == params.customer_id))
    elif params.customer_email:
        customer = await session.scalar(
            select(Customer).where(Customer.email == params.customer_email.strip().lower())
        )

    if customer is None:
        return CustomerHistoryOutput(found=False, customer=None, prior_cases=[])

    cases_stmt = (
        select(RefundCase)
        .where(RefundCase.customer_id == customer.id)
        .order_by(RefundCase.created_at.desc())
        .limit(25)
    )
    if params.exclude_case_id is not None:
        cases_stmt = cases_stmt.where(RefundCase.id != params.exclude_case_id)

    prior_rows = (await session.execute(cases_stmt)).scalars().all()
    return CustomerHistoryOutput(
        found=True,
        customer=CustomerProfileDTO(
            id=customer.id,
            external_id=customer.external_id,
            email=customer.email,
            full_name=customer.full_name,
            tier=customer.tier,
            account_age_days=customer.account_age_days,
            lifetime_orders_count=customer.lifetime_orders_count,
            lifetime_spend_cents=customer.lifetime_spend_cents,
        ),
        prior_cases=[
            PriorCaseSummaryDTO(
                id=c.id,
                case_number=c.case_number,
                order_id=c.order_id,
                category=c.category,
                requested_amount_cents=c.requested_amount_cents,
                approved_amount_cents=c.approved_amount_cents,
                currency=c.currency,
                status=c.status,
                created_at=c.created_at,
            )
            for c in prior_rows
        ],
    )
