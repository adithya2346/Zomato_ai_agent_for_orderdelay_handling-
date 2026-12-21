"""phase9_performance_indexes

Revision ID: 0005_phase9_performance_indexes
Revises: 0004_phase8_users_and_rbac
Create Date: 2026-12-21 17:30:00.000000

Additive performance indexes identified in the Phase 9.1 database audit.

This migration only *adds* indexes (and removes them again on downgrade); it does
not touch any column, constraint, or relationship, so all existing records are
preserved unchanged.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005_phase9_performance_indexes"
down_revision: str | None = "0004_phase8_users_and_rbac"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# (index_name, table_name, column_expression) for the descending created/sent-at indexes.
_DESC_INDEXES: tuple[tuple[str, str, str], ...] = (
    ("ix_orders_created_at", "orders", "created_at DESC"),
    ("ix_notifications_sent_at", "notifications", "sent_at DESC"),
    ("ix_rider_alerts_created_at", "rider_alerts", "created_at DESC"),
    ("ix_escalations_created_at", "escalations", "created_at DESC"),
    ("ix_order_investigations_created_at", "order_investigations", "created_at DESC"),
)


def upgrade() -> None:
    # CREATE INDEX CONCURRENTLY cannot run inside a transaction block, so the indexes
    # are built inside Alembic's autocommit block. This avoids holding write locks on
    # live tables during production deployment.
    with op.get_context().autocommit_block():
        for index_name, table_name, expression in _DESC_INDEXES:
            op.create_index(
                index_name,
                table_name,
                [sa.text(expression)],
                unique=False,
                postgresql_concurrently=True,
            )
        op.create_index(
            "ix_complaints_customer_id",
            "complaints",
            ["customer_id"],
            unique=False,
            postgresql_concurrently=True,
        )


def downgrade() -> None:
    # Drop only the indexes created by upgrade(); no data or schema objects are affected.
    with op.get_context().autocommit_block():
        op.drop_index(
            "ix_complaints_customer_id",
            table_name="complaints",
            postgresql_concurrently=True,
        )
        for index_name, table_name, _expression in reversed(_DESC_INDEXES):
            op.drop_index(
                index_name,
                table_name=table_name,
                postgresql_concurrently=True,
            )
