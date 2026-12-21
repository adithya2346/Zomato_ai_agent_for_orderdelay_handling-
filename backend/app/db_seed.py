import asyncio
import logging
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.models import PolicyRule, Restaurant, Rider, User

logger = logging.getLogger(__name__)

DEFAULT_RESTAURANTS = [
    {
        "name": "Biryani Blues Indiranagar",
        "cuisine_type": "North Indian",
        "city_zone": "Indiranagar",
        "avg_prep_time_mins": 22.0,
        "current_kitchen_load": 0.65,
        "active_orders_count": 14,
        "rating": 4.4,
    },
    {
        "name": "Truffles Koramangala",
        "cuisine_type": "American",
        "city_zone": "Koramangala",
        "avg_prep_time_mins": 18.0,
        "current_kitchen_load": 0.45,
        "active_orders_count": 9,
        "rating": 4.6,
    },
    {
        "name": "Rameshwaram Cafe HSR",
        "cuisine_type": "South Indian",
        "city_zone": "HSR Layout",
        "avg_prep_time_mins": 12.0,
        "current_kitchen_load": 0.80,
        "active_orders_count": 24,
        "rating": 4.7,
    },
    {
        "name": "Pizza Bakery Church Street",
        "cuisine_type": "Italian",
        "city_zone": "CBD",
        "avg_prep_time_mins": 25.0,
        "current_kitchen_load": 0.55,
        "active_orders_count": 11,
        "rating": 4.5,
    },
    {
        "name": "Wok Monk Whitefield",
        "cuisine_type": "Asian",
        "city_zone": "Whitefield",
        "avg_prep_time_mins": 20.0,
        "current_kitchen_load": 0.30,
        "active_orders_count": 5,
        "rating": 4.3,
    },
]

DEFAULT_RIDERS = [
    {
        "name": "Arjun Kumar",
        "phone": "+919845000001",
        "vehicle_type": "bike",
        "status": "available",
        "current_lat": 12.9716,
        "current_lng": 77.6412,
        "avg_speed_kmh": 26.0,
        "active_deliveries": 0,
    },
    {
        "name": "Ravi Shankar",
        "phone": "+919845000002",
        "vehicle_type": "ev_bike",
        "status": "in_transit",
        "current_lat": 12.9352,
        "current_lng": 77.6245,
        "avg_speed_kmh": 24.5,
        "active_deliveries": 1,
    },
    {
        "name": "Imran Pasha",
        "phone": "+919845000003",
        "vehicle_type": "scooter",
        "status": "available",
        "current_lat": 12.9121,
        "current_lng": 77.6446,
        "avg_speed_kmh": 22.0,
        "active_deliveries": 0,
    },
    {
        "name": "Karthik Nair",
        "phone": "+919845000004",
        "vehicle_type": "bike",
        "status": "assigned",
        "current_lat": 12.9784,
        "current_lng": 77.5913,
        "avg_speed_kmh": 28.0,
        "active_deliveries": 1,
    },
    {
        "name": "Suresh Gowda",
        "phone": "+919845000005",
        "vehicle_type": "bicycle",
        "status": "available",
        "current_lat": 12.9698,
        "current_lng": 77.7500,
        "avg_speed_kmh": 15.0,
        "active_deliveries": 0,
    },
]

DEFAULT_POLICY_RULES = [
    {
        "name": "minor_delay_notification",
        "description": "Delays of 10-19 mins: proactive notification and rider priority alert, no refund.",
        "complaint_category": "delivery_delay",
        "min_delay_mins": 10,
        "refund_percent": 0.0,
        "gold_bonus_percent": 0.0,
        "max_refund_amount": Decimal("0.00"),
        "auto_approve_limit": Decimal("0.00"),
        "require_escalation_above": Decimal("0.00"),
        "max_customer_refunds_30d": 5,
        "is_active": True,
    },
    {
        "name": "moderate_delay_partial_refund",
        "description": "Delays of 20-34 mins: eligible for 25% partial refund up to INR 150.",
        "complaint_category": "delivery_delay",
        "min_delay_mins": 20,
        "refund_percent": 25.0,
        "gold_bonus_percent": 10.0,
        "max_refund_amount": Decimal("150.00"),
        "auto_approve_limit": Decimal("150.00"),
        "require_escalation_above": Decimal("150.00"),
        "max_customer_refunds_30d": 3,
        "is_active": True,
    },
    {
        "name": "severe_delay_compensation",
        "description": "Delays >= 35 mins: eligible for 50% refund up to INR 300; > INR 250 requires escalation.",
        "complaint_category": "delivery_delay",
        "min_delay_mins": 35,
        "refund_percent": 50.0,
        "gold_bonus_percent": 15.0,
        "max_refund_amount": Decimal("300.00"),
        "auto_approve_limit": Decimal("250.00"),
        "require_escalation_above": Decimal("250.00"),
        "max_customer_refunds_30d": 3,
        "is_active": True,
    },
    {
        "name": "missing_or_incorrect_items",
        "description": "Missing or incorrect items: 40% partial refund up to INR 250.",
        "complaint_category": "missing_items",
        "min_delay_mins": 0,
        "refund_percent": 40.0,
        "gold_bonus_percent": 10.0,
        "max_refund_amount": Decimal("250.00"),
        "auto_approve_limit": Decimal("200.00"),
        "require_escalation_above": Decimal("200.00"),
        "max_customer_refunds_30d": 3,
        "is_active": True,
    },
    {
        "name": "cancelled_order_full_refund",
        "description": "Cancelled order compensation: up to 100% refund capped at INR 500; > INR 400 escalates.",
        "complaint_category": "cancelled_order",
        "min_delay_mins": 0,
        "refund_percent": 100.0,
        "gold_bonus_percent": 0.0,
        "max_refund_amount": Decimal("500.00"),
        "auto_approve_limit": Decimal("400.00"),
        "require_escalation_above": Decimal("400.00"),
        "max_customer_refunds_30d": 4,
        "is_active": True,
    },
    {
        "name": "gold_member_delay_benefit",
        "description": "Zomato Gold benefit for >= 15 min delay: 20% refund + Gold credit bonus up to INR 200.",
        "complaint_category": "gold_delay",
        "min_delay_mins": 15,
        "refund_percent": 20.0,
        "gold_bonus_percent": 15.0,
        "max_refund_amount": Decimal("200.00"),
        "auto_approve_limit": Decimal("200.00"),
        "require_escalation_above": Decimal("200.00"),
        "max_customer_refunds_30d": 5,
        "is_active": True,
    },
]


async def _seed_user(session: AsyncSession, email: str, password: str, role: str) -> int:
    """Provision one operator account from environment-supplied credentials.

    An empty email or password skips the account (nothing is hardcoded), and an
    email that already exists is left untouched so re-seeding never silently
    resets a password. Returns 1 when a new account was added, else 0.
    """
    email = email.strip()
    if not email or not password:
        return 0
    if await session.scalar(select(User.id).where(User.email == email)) is not None:
        return 0
    session.add(
        User(
            email=email,
            hashed_password=hash_password(password),
            role=role,
            is_active=True,
        )
    )
    return 1


async def seed_database(session: AsyncSession) -> dict[str, int]:
    """Insert default restaurants, riders, policy rules, and operator accounts."""
    inserted = {"restaurants": 0, "riders": 0, "policy_rules": 0, "users": 0}

    for item in DEFAULT_RESTAURANTS:
        exists = await session.scalar(
            select(Restaurant.id).where(Restaurant.name == item["name"])
        )
        if not exists:
            session.add(Restaurant(**item))
            inserted["restaurants"] += 1

    for item in DEFAULT_RIDERS:
        exists = await session.scalar(select(Rider.id).where(Rider.phone == item["phone"]))
        if not exists:
            session.add(Rider(**item))
            inserted["riders"] += 1

    for item in DEFAULT_POLICY_RULES:
        existing_policy = await session.scalar(
            select(PolicyRule).where(PolicyRule.name == item["name"])
        )
        if existing_policy is None:
            session.add(PolicyRule(**item))
            inserted["policy_rules"] += 1
        elif existing_policy.gold_bonus_percent != item["gold_bonus_percent"]:
            existing_policy.gold_bonus_percent = item["gold_bonus_percent"]
            existing_policy.complaint_category = item["complaint_category"]

    settings = get_settings()
    for email, password, role in (
        (settings.seed_admin_email, settings.seed_admin_password, "admin"),
        (settings.seed_operations_email, settings.seed_operations_password, "operations"),
    ):
        inserted["users"] += await _seed_user(session, email, password, role)

    await session.commit()
    return inserted


async def main() -> None:
    configure_logging()
    async with AsyncSessionLocal() as session:
        counts = await seed_database(session)
        logger.info("Database seeding completed: %s", counts)


if __name__ == "__main__":
    asyncio.run(main())
