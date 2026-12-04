"""Controlled customer notification tool with idempotency and simulated delivery."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer_message import CustomerMessage
from app.schemas.tools import SendCustomerMessageInput, SendCustomerMessageOutput
from app.services.audit_service import append_audit_log


async def send_customer_message(
    session: AsyncSession,
    params: SendCustomerMessageInput,
) -> SendCustomerMessageOutput:
    """Record and synthetically deliver a customer notification idempotently."""
    existing = await session.scalar(
        select(CustomerMessage).where(
            CustomerMessage.idempotency_key == params.idempotency_key
        )
    )
    if existing is not None:
        return SendCustomerMessageOutput(
            message_id=existing.id,
            idempotency_key=existing.idempotency_key,
            delivery_status=existing.delivery_status,
            idempotent_replay=True,
        )

    msg = CustomerMessage(
        case_id=params.case_id,
        idempotency_key=params.idempotency_key,
        template_name=params.template_name,
        recipient_email=params.recipient_email,
        subject=params.subject,
        body=params.body,
        delivery_status="sent_synthetic",
    )
    session.add(msg)
    await session.flush()

    await append_audit_log(
        session,
        actor_type="agent",
        actor_id="notify_customer",
        action="customer_notified",
        resource_type="customer_message",
        resource_id=str(msg.id),
        case_id=params.case_id,
        details={
            "template_name": params.template_name,
            "idempotency_key": params.idempotency_key,
            "delivery_status": msg.delivery_status,
        },
    )

    return SendCustomerMessageOutput(
        message_id=msg.id,
        idempotency_key=msg.idempotency_key,
        delivery_status=msg.delivery_status,
        idempotent_replay=False,
    )
