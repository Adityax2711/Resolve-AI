"""Idempotent synthetic seed script for users, customers, orders, and refund policies."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.audit_log import AuditLog
from app.models.customer import Customer
from app.models.order import Order
from app.models.policy import PolicyDocument
from app.models.user import User
from app.services.audit_service import append_audit_log

DEV_DEFAULT_PASSWORD = "ResolveAI-Dev-2026!"

SEED_USERS: list[dict[str, str]] = [
    {
        "email": "admin@resolveai.dev",
        "full_name": "Alex Morgan (Admin)",
        "role": "admin",
    },
    {
        "email": "senior@resolveai.dev",
        "full_name": "Priya Nair (Senior Reviewer)",
        "role": "senior_reviewer",
    },
    {
        "email": "reviewer@resolveai.dev",
        "full_name": "Jordan Lee (Reviewer)",
        "role": "reviewer",
    },
    {
        "email": "analyst@resolveai.dev",
        "full_name": "Samira Patel (Analyst)",
        "role": "analyst",
    },
]

SEED_CUSTOMERS: list[dict[str, Any]] = [
    {
        "external_id": "CUST-1001",
        "email": "alice.johnson@example.com",
        "full_name": "Alice Johnson",
        "tier": "standard",
        "account_age_days": 420,
        "lifetime_orders_count": 14,
        "lifetime_spend_cents": 124500,
    },
    {
        "external_id": "CUST-1002",
        "email": "marcus.chen@example.com",
        "full_name": "Marcus Chen",
        "tier": "vip",
        "account_age_days": 980,
        "lifetime_orders_count": 38,
        "lifetime_spend_cents": 542000,
    },
    {
        "external_id": "CUST-1003",
        "email": "diana.frost@example.com",
        "full_name": "Diana Frost",
        "tier": "flagged",
        "account_age_days": 9,
        "lifetime_orders_count": 5,
        "lifetime_spend_cents": 89000,
    },
    {
        "external_id": "CUST-1004",
        "email": "carlos.vega@example.com",
        "full_name": "Carlos Vega",
        "tier": "standard",
        "account_age_days": 190,
        "lifetime_orders_count": 6,
        "lifetime_spend_cents": 48000,
    },
]

SEED_POLICIES: list[dict[str, Any]] = [
    {
        "slug": "policy-damaged-item-30d",
        "title": "Damaged or Defective Item Refund Policy",
        "category": "damaged",
        "version": "1.0",
        "content": (
            "Customers reporting physically damaged, broken, or defective items within 30 days "
            "of delivery are eligible for a full refund or replacement. Low-risk claims up to "
            "$150.00 may be approved autonomously; claims above $150.00 require human review."
        ),
        "metadata": {
            "max_days": 30,
            "grace_days": 5,
            "auto_approve_cap_cents": 15000,
            "category_auto_eligible": True,
        },
    },
    {
        "slug": "policy-wrong-item-30d",
        "title": "Wrong Item Shipped Resolution Policy",
        "category": "wrong_item",
        "version": "1.0",
        "content": (
            "If an order arrives with an incorrect SKU, color, or size within 30 days of "
            "delivery, the customer qualifies for a full refund of the affected line item."
        ),
        "metadata": {
            "max_days": 30,
            "grace_days": 5,
            "auto_approve_cap_cents": 15000,
            "category_auto_eligible": True,
        },
    },
    {
        "slug": "policy-missing-item-14d",
        "title": "Missing Item or Short Shipment Policy",
        "category": "missing_item",
        "version": "1.0",
        "content": (
            "Claims for missing items from a delivered package must be filed within 14 days of "
            "carrier delivery confirmation. Partial refunds match the missing item value."
        ),
        "metadata": {
            "max_days": 14,
            "grace_days": 3,
            "auto_approve_cap_cents": 15000,
            "category_auto_eligible": True,
        },
    },
    {
        "slug": "policy-late-delivery-guarantee",
        "title": "Late Delivery Shipping Fee & Partial Refund Policy",
        "category": "late_delivery",
        "version": "1.0",
        "content": (
            "Orders delivered more than 5 business days past the promised delivery window qualify "
            "for shipping reimbursement or a 20% goodwill partial refund up to $150.00."
        ),
        "metadata": {
            "max_days": 30,
            "grace_days": 5,
            "auto_approve_cap_cents": 15000,
            "category_auto_eligible": True,
        },
    },
    {
        "slug": "policy-duplicate-charge-60d",
        "title": "Duplicate Billing Charge Reimbursement Policy",
        "category": "duplicate_charge",
        "version": "1.0",
        "content": (
            "Verified duplicate charges on the same order within 60 days are eligible for "
            "immediate refund of the duplicate charge amount once order ledger totals confirm."
        ),
        "metadata": {
            "max_days": 60,
            "grace_days": 0,
            "auto_approve_cap_cents": 15000,
            "category_auto_eligible": True,
        },
    },
    {
        "slug": "policy-buyers-remorse-review",
        "title": "Standard Return & Buyer's Remorse Policy",
        "category": "buyers_remorse",
        "version": "1.0",
        "content": (
            "Non-defective returns due to buyer's remorse within 30 days require return "
            "verification and human reviewer approval before issuing a refund."
        ),
        "metadata": {
            "max_days": 30,
            "grace_days": 0,
            "auto_approve_cap_cents": 0,
            "category_auto_eligible": False,
        },
    },
]


async def seed_database(session: AsyncSession) -> dict[str, int]:
    """Idempotently seed synthetic users, customers, orders, policies, and genesis audit log."""
    counts = {"users": 0, "customers": 0, "orders": 0, "policies": 0, "audit_logs": 0}

    for user_data in SEED_USERS:
        existing_user = await session.scalar(
            select(User).where(User.email == user_data["email"])
        )
        if existing_user is None:
            session.add(
                User(
                    email=user_data["email"],
                    full_name=user_data["full_name"],
                    password_hash=hash_password(DEV_DEFAULT_PASSWORD),
                    role=user_data["role"],
                    is_active=True,
                )
            )
            counts["users"] += 1

    customer_map: dict[str, Customer] = {}
    for cust_data in SEED_CUSTOMERS:
        existing_cust = await session.scalar(
            select(Customer).where(Customer.external_id == cust_data["external_id"])
        )
        if existing_cust is None:
            existing_cust = Customer(**cust_data)
            session.add(existing_cust)
            counts["customers"] += 1
        customer_map[cust_data["external_id"]] = existing_cust

    await session.flush()

    now = datetime.now(UTC)
    seed_orders: list[dict[str, Any]] = [
        {
            "order_number": "ORD-10001",
            "customer_id": customer_map["CUST-1001"].id,
            "status": "delivered",
            "total_amount_cents": 4500,
            "refunded_amount_cents": 0,
            "currency": "USD",
            "items": [
                {
                    "sku": "MUG-CER-01",
                    "name": "Artisan Ceramic Mug",
                    "qty": 1,
                    "unit_price_cents": 4500,
                }
            ],
            "ordered_at": now - timedelta(days=10),
            "delivered_at": now - timedelta(days=6),
        },
        {
            "order_number": "ORD-10002",
            "customer_id": customer_map["CUST-1002"].id,
            "status": "delivered",
            "total_amount_cents": 32000,
            "refunded_amount_cents": 0,
            "currency": "USD",
            "items": [
                {
                    "sku": "HDPH-PRO-9",
                    "name": "Studio Wireless Headphones",
                    "qty": 1,
                    "unit_price_cents": 32000,
                }
            ],
            "ordered_at": now - timedelta(days=8),
            "delivered_at": now - timedelta(days=4),
        },
        {
            "order_number": "ORD-10003",
            "customer_id": customer_map["CUST-1003"].id,
            "status": "delivered",
            "total_amount_cents": 12000,
            "refunded_amount_cents": 0,
            "currency": "USD",
            "items": [
                {
                    "sku": "KB-MECH-02",
                    "name": "Compact Mechanical Keyboard",
                    "qty": 1,
                    "unit_price_cents": 12000,
                }
            ],
            "ordered_at": now - timedelta(days=5),
            "delivered_at": now - timedelta(days=2),
        },
        {
            "order_number": "ORD-10004",
            "customer_id": customer_map["CUST-1004"].id,
            "status": "delivered",
            "total_amount_cents": 7500,
            "refunded_amount_cents": 0,
            "currency": "USD",
            "items": [
                {
                    "sku": "LP-SLEEVE-14",
                    "name": "Leather Laptop Sleeve",
                    "qty": 1,
                    "unit_price_cents": 7500,
                }
            ],
            "ordered_at": now - timedelta(days=55),
            "delivered_at": now - timedelta(days=50),
        },
        {
            "order_number": "ORD-10005",
            "customer_id": customer_map["CUST-1001"].id,
            "status": "refunded",
            "total_amount_cents": 2900,
            "refunded_amount_cents": 2900,
            "currency": "USD",
            "items": [
                {
                    "sku": "CBL-USB-C",
                    "name": "Braided USB-C Cable Pack",
                    "qty": 1,
                    "unit_price_cents": 2900,
                }
            ],
            "ordered_at": now - timedelta(days=20),
            "delivered_at": now - timedelta(days=17),
        },
        {
            "order_number": "ORD-10006",
            "customer_id": customer_map["CUST-1002"].id,
            "status": "in_transit",
            "total_amount_cents": 11000,
            "refunded_amount_cents": 0,
            "currency": "USD",
            "items": [
                {
                    "sku": "DOCK-TB4",
                    "name": "Thunderbolt Desk Hub",
                    "qty": 1,
                    "unit_price_cents": 11000,
                }
            ],
            "ordered_at": now - timedelta(days=2),
            "delivered_at": None,
        },
    ]

    for order_data in seed_orders:
        existing_order = await session.scalar(
            select(Order).where(Order.order_number == order_data["order_number"])
        )
        if existing_order is None:
            session.add(Order(**order_data))
            counts["orders"] += 1

    for policy_data in SEED_POLICIES:
        existing_policy = await session.scalar(
            select(PolicyDocument).where(PolicyDocument.slug == policy_data["slug"])
        )
        if existing_policy is None:
            session.add(
                PolicyDocument(
                    slug=policy_data["slug"],
                    title=policy_data["title"],
                    category=policy_data["category"],
                    version=policy_data["version"],
                    content=policy_data["content"],
                    policy_metadata=policy_data["metadata"],
                    is_active=True,
                )
            )
            counts["policies"] += 1

    await session.flush()

    audit_count = await session.scalar(select(func.count(AuditLog.seq_id)))
    if (audit_count or 0) == 0:
        await append_audit_log(
            session,
            actor_type="system",
            actor_id="seed_database",
            action="SYSTEM_SEEDED",
            resource_type="system",
            resource_id="phase1_bootstrap",
            details={"counts": counts},
        )
        counts["audit_logs"] += 1

    await session.commit()
    return counts
