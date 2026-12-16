"""phase4_investigations

Revision ID: 0003_phase4_investigations
Revises: 0002_phase3_policy_and_safety
Create Date: 2026-12-16 20:10:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003_phase4_investigations"
down_revision: str | None = "0002_phase3_policy_and_safety"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "order_investigations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("complaint_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("investigation_summary", sa.Text(), nullable=False),
        sa.Column("identified_issue", sa.String(length=120), nullable=False),
        sa.Column("supporting_evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("risk_level", sa.String(length=20), nullable=False),
        sa.Column("recommended_action", sa.String(length=40), nullable=False),
        sa.Column("recommended_refund_amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("recommended_credit_amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=False),
        sa.Column("requires_human_escalation", sa.Boolean(), nullable=False),
        sa.Column("policy_validated", sa.Boolean(), nullable=False),
        sa.Column("policy_outcome", sa.String(length=60), nullable=False),
        sa.Column("policy_reason", sa.Text(), nullable=False),
        sa.Column("llm_provider_used", sa.String(length=40), nullable=False),
        sa.Column("used_fallback", sa.Boolean(), nullable=False),
        sa.Column("raw_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "confidence_score >= 0.0 AND confidence_score <= 1.0",
            name="ck_investigations_confidence_range",
        ),
        sa.CheckConstraint(
            "recommended_credit_amount >= 0", name="ck_investigations_credit_nonneg"
        ),
        sa.CheckConstraint(
            "recommended_refund_amount >= 0", name="ck_investigations_refund_nonneg"
        ),
        sa.CheckConstraint(
            "risk_level IN ('low', 'medium', 'high', 'critical')",
            name="ck_investigations_valid_risk_level",
        ),
        sa.CheckConstraint(
            "status IN ('completed', 'escalated', 'failed')",
            name="ck_investigations_valid_status",
        ),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_order_investigations_order_created",
        "order_investigations",
        ["order_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_order_investigations_status",
        "order_investigations",
        ["status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_order_investigations_status", table_name="order_investigations")
    op.drop_index("ix_order_investigations_order_created", table_name="order_investigations")
    op.drop_table("order_investigations")
