"""phase3_policy_and_safety_fields

Revision ID: 0002_phase3_policy_and_safety
Revises: 0001_initial_schema
Create Date: 2026-12-16 20:05:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002_phase3_policy_and_safety"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column(
            "customer_membership_tier",
            sa.String(length=20),
            server_default="standard",
            nullable=False,
        ),
    )
    op.add_column(
        "orders",
        sa.Column(
            "is_gold_member",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_orders_valid_membership_tier",
        "orders",
        "customer_membership_tier IN ('standard', 'silver', 'gold')",
    )

    op.add_column(
        "policy_rules",
        sa.Column(
            "complaint_category",
            sa.String(length=60),
            server_default="delivery_delay",
            nullable=False,
        ),
    )
    op.add_column(
        "policy_rules",
        sa.Column(
            "gold_bonus_percent",
            sa.Float(),
            server_default="0.0",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_policy_gold_bonus_range",
        "policy_rules",
        "gold_bonus_percent >= 0.0 AND gold_bonus_percent <= 50.0",
    )

    op.add_column(
        "resolutions",
        sa.Column(
            "credit_amount",
            sa.Numeric(precision=10, scale=2),
            server_default="0.00",
            nullable=False,
        ),
    )
    op.add_column(
        "resolutions",
        sa.Column("idempotency_key", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "resolutions",
        sa.Column("transaction_ref", sa.String(length=64), nullable=True),
    )
    op.create_check_constraint(
        "ck_resolutions_credit_nonneg",
        "resolutions",
        "credit_amount >= 0",
    )
    op.create_unique_constraint("uq_resolutions_idempotency_key", "resolutions", ["idempotency_key"])
    op.create_unique_constraint("uq_resolutions_transaction_ref", "resolutions", ["transaction_ref"])

    op.add_column(
        "rider_alerts",
        sa.Column(
            "urgency",
            sa.String(length=20),
            server_default="medium",
            nullable=False,
        ),
    )
    op.add_column(
        "rider_alerts",
        sa.Column(
            "reason",
            sa.Text(),
            server_default="",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_rider_alerts_valid_urgency",
        "rider_alerts",
        "urgency IN ('low', 'medium', 'high', 'critical')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_rider_alerts_valid_urgency", "rider_alerts", type_="check")
    op.drop_column("rider_alerts", "reason")
    op.drop_column("rider_alerts", "urgency")

    op.drop_constraint("uq_resolutions_transaction_ref", "resolutions", type_="unique")
    op.drop_constraint("uq_resolutions_idempotency_key", "resolutions", type_="unique")
    op.drop_constraint("ck_resolutions_credit_nonneg", "resolutions", type_="check")
    op.drop_column("resolutions", "transaction_ref")
    op.drop_column("resolutions", "idempotency_key")
    op.drop_column("resolutions", "credit_amount")

    op.drop_constraint("ck_policy_gold_bonus_range", "policy_rules", type_="check")
    op.drop_column("policy_rules", "gold_bonus_percent")
    op.drop_column("policy_rules", "complaint_category")

    op.drop_constraint("ck_orders_valid_membership_tier", "orders", type_="check")
    op.drop_column("orders", "is_gold_member")
    op.drop_column("orders", "customer_membership_tier")
