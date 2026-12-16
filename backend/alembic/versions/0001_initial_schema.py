"""initial_schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-16 18:15:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "restaurants",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("cuisine_type", sa.String(length=80), nullable=False),
        sa.Column("city_zone", sa.String(length=80), nullable=False),
        sa.Column("avg_prep_time_mins", sa.Float(), nullable=False),
        sa.Column("current_kitchen_load", sa.Float(), nullable=False),
        sa.Column("active_orders_count", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("active_orders_count >= 0", name="ck_restaurants_active_orders_nonneg"),
        sa.CheckConstraint("avg_prep_time_mins > 0", name="ck_restaurants_avg_prep_positive"),
        sa.CheckConstraint(
            "current_kitchen_load >= 0.0 AND current_kitchen_load <= 1.0",
            name="ck_restaurants_kitchen_load_range",
        ),
        sa.CheckConstraint("rating >= 0.0 AND rating <= 5.0", name="ck_restaurants_rating_range"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_index(
        "ix_restaurants_cuisine_load",
        "restaurants",
        ["cuisine_type", "current_kitchen_load"],
        unique=False,
    )

    op.create_table(
        "riders",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=False),
        sa.Column("vehicle_type", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("current_lat", sa.Float(), nullable=False),
        sa.Column("current_lng", sa.Float(), nullable=False),
        sa.Column("avg_speed_kmh", sa.Float(), nullable=False),
        sa.Column("active_deliveries", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("active_deliveries >= 0", name="ck_riders_active_deliveries_nonneg"),
        sa.CheckConstraint("avg_speed_kmh > 0", name="ck_riders_avg_speed_positive"),
        sa.CheckConstraint(
            "status IN ('available', 'assigned', 'in_transit', 'offline')",
            name="ck_riders_valid_status",
        ),
        sa.CheckConstraint(
            "vehicle_type IN ('bike', 'scooter', 'ev_bike', 'bicycle')",
            name="ck_riders_valid_vehicle",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("phone"),
    )
    op.create_index("ix_riders_status_zone", "riders", ["status", "active_deliveries"], unique=False)

    op.create_table(
        "policy_rules",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("min_delay_mins", sa.Integer(), nullable=False),
        sa.Column("refund_percent", sa.Float(), nullable=False),
        sa.Column("max_refund_amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("auto_approve_limit", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("require_escalation_above", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("max_customer_refunds_30d", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("auto_approve_limit >= 0", name="ck_policy_auto_approve_nonneg"),
        sa.CheckConstraint("max_customer_refunds_30d >= 1", name="ck_policy_max_customer_refunds_positive"),
        sa.CheckConstraint("max_refund_amount >= 0", name="ck_policy_max_refund_nonneg"),
        sa.CheckConstraint("min_delay_mins >= 0", name="ck_policy_min_delay_nonneg"),
        sa.CheckConstraint(
            "refund_percent >= 0.0 AND refund_percent <= 100.0",
            name="ck_policy_refund_percent_range",
        ),
        sa.CheckConstraint("require_escalation_above >= 0", name="ck_policy_escalation_threshold_nonneg"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_index("ix_policy_rules_active_delay", "policy_rules", ["is_active", "min_delay_mins"], unique=False)

    op.create_table(
        "orders",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("order_code", sa.String(length=32), nullable=False),
        sa.Column("customer_id", sa.String(length=64), nullable=False),
        sa.Column("restaurant_id", sa.Integer(), nullable=False),
        sa.Column("rider_id", sa.Integer(), nullable=True),
        sa.Column("order_total", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column("distance_km", sa.Float(), nullable=False),
        sa.Column("traffic_level", sa.Integer(), nullable=False),
        sa.Column("weather_condition", sa.String(length=30), nullable=False),
        sa.Column("promised_time_mins", sa.Integer(), nullable=False),
        sa.Column("elapsed_mins", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("distance_km > 0", name="ck_orders_distance_positive"),
        sa.CheckConstraint("elapsed_mins >= 0", name="ck_orders_elapsed_nonneg"),
        sa.CheckConstraint("item_count >= 1", name="ck_orders_item_count_positive"),
        sa.CheckConstraint("order_total >= 0", name="ck_orders_total_nonneg"),
        sa.CheckConstraint("promised_time_mins > 0", name="ck_orders_promised_positive"),
        sa.CheckConstraint("traffic_level >= 1 AND traffic_level <= 5", name="ck_orders_traffic_range"),
        sa.CheckConstraint(
            "status IN ('placed', 'preparing', 'picked_up', 'in_transit', 'delayed', 'delivered', 'cancelled')",
            name="ck_orders_valid_status",
        ),
        sa.CheckConstraint(
            "weather_condition IN ('clear', 'cloudy', 'rain', 'heavy_rain', 'storm')",
            name="ck_orders_valid_weather",
        ),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["rider_id"], ["riders.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_code"),
    )
    op.create_index("ix_orders_customer_created", "orders", ["customer_id", "created_at"], unique=False)
    op.create_index("ix_orders_restaurant_id", "orders", ["restaurant_id"], unique=False)
    op.create_index("ix_orders_rider_id", "orders", ["rider_id"], unique=False)
    op.create_index("ix_orders_status_created", "orders", ["status", "created_at"], unique=False)

    op.create_table(
        "risk_predictions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("predicted_delay_mins", sa.Float(), nullable=False),
        sa.Column("sla_breach_prob", sa.Float(), nullable=False),
        sa.Column("risk_tier", sa.String(length=20), nullable=False),
        sa.Column("top_factors", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("model_version", sa.String(length=40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("predicted_delay_mins >= 0", name="ck_predictions_delay_nonneg"),
        sa.CheckConstraint(
            "risk_tier IN ('low', 'medium', 'high', 'critical')",
            name="ck_predictions_valid_tier",
        ),
        sa.CheckConstraint(
            "sla_breach_prob >= 0.0 AND sla_breach_prob <= 1.0",
            name="ck_predictions_prob_range",
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_risk_predictions_order_created", "risk_predictions", ["order_id", "created_at"], unique=False)
    op.create_index("ix_risk_predictions_tier", "risk_predictions", ["risk_tier"], unique=False)

    op.create_table(
        "complaints",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=60), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name="ck_complaints_valid_severity",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'investigating', 'resolved', 'escalated', 'dismissed')",
            name="ck_complaints_valid_status",
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_complaints_order_id", "complaints", ["order_id"], unique=False)
    op.create_index("ix_complaints_status_created", "complaints", ["status", "created_at"], unique=False)

    op.create_table(
        "resolutions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("proposed_action", sa.String(length=40), nullable=False),
        sa.Column("approved_action", sa.String(length=40), nullable=False),
        sa.Column("refund_amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("policy_passed", sa.Boolean(), nullable=False),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "approved_action IN ('notify_only', 'reroute_rider', 'voucher', 'partial_refund', 'full_refund', 'escalate_human', 'rejected')",
            name="ck_resolutions_valid_approved_action",
        ),
        sa.CheckConstraint(
            "proposed_action IN ('notify_only', 'reroute_rider', 'voucher', 'partial_refund', 'full_refund', 'escalate_human')",
            name="ck_resolutions_valid_proposed_action",
        ),
        sa.CheckConstraint("refund_amount >= 0", name="ck_resolutions_refund_nonneg"),
        sa.CheckConstraint(
            "status IN ('pending_validation', 'executed', 'escalated', 'rejected')",
            name="ck_resolutions_valid_status",
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_id"),
    )
    op.create_index("ix_resolutions_status_executed", "resolutions", ["status", "executed_at"], unique=False)

    op.create_table(
        "escalations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("resolution_id", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("assigned_to", sa.String(length=120), nullable=True),
        sa.Column("decision", sa.String(length=30), nullable=False),
        sa.Column("reviewer_notes", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "decision IN ('pending', 'approved', 'modified', 'rejected')",
            name="ck_escalations_valid_decision",
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resolution_id"], ["resolutions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("resolution_id"),
    )
    op.create_index("ix_escalations_decision_created", "escalations", ["decision", "created_at"], unique=False)
    op.create_index("ix_escalations_order_id", "escalations", ["order_id"], unique=False)

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("recipient_id", sa.String(length=64), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("channel IN ('push', 'sms', 'email', 'in_app')", name="ck_notifications_valid_channel"),
        sa.CheckConstraint("status IN ('queued', 'sent', 'failed')", name="ck_notifications_valid_status"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notifications_order_sent", "notifications", ["order_id", "sent_at"], unique=False)

    op.create_table(
        "rider_alerts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("rider_id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("alert_type", sa.String(length=40), nullable=False),
        sa.Column("suggested_action", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "alert_type IN ('reroute', 'priority_pickup', 'traffic_warning', 'delay_mitigation')",
            name="ck_rider_alerts_valid_type",
        ),
        sa.CheckConstraint("status IN ('dispatched', 'acknowledged', 'expired')", name="ck_rider_alerts_valid_status"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["rider_id"], ["riders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rider_alerts_order_id", "rider_alerts", ["order_id"], unique=False)
    op.create_index("ix_rider_alerts_rider_created", "rider_alerts", ["rider_id", "created_at"], unique=False)

    op.create_table(
        "agent_audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("tool_calls", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("llm_reasoning", sa.Text(), nullable=False),
        sa.Column("policy_checks", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("final_outcome", sa.String(length=60), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_audit_logs_order_created", "agent_audit_logs", ["order_id", "created_at"], unique=False)
    op.create_index("ix_agent_audit_logs_outcome", "agent_audit_logs", ["final_outcome"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_agent_audit_logs_outcome", table_name="agent_audit_logs")
    op.drop_index("ix_agent_audit_logs_order_created", table_name="agent_audit_logs")
    op.drop_table("agent_audit_logs")

    op.drop_index("ix_rider_alerts_rider_created", table_name="rider_alerts")
    op.drop_index("ix_rider_alerts_order_id", table_name="rider_alerts")
    op.drop_table("rider_alerts")

    op.drop_index("ix_notifications_order_sent", table_name="notifications")
    op.drop_table("notifications")

    op.drop_index("ix_escalations_order_id", table_name="escalations")
    op.drop_index("ix_escalations_decision_created", table_name="escalations")
    op.drop_table("escalations")

    op.drop_index("ix_resolutions_status_executed", table_name="resolutions")
    op.drop_table("resolutions")

    op.drop_index("ix_complaints_status_created", table_name="complaints")
    op.drop_index("ix_complaints_order_id", table_name="complaints")
    op.drop_table("complaints")

    op.drop_index("ix_risk_predictions_tier", table_name="risk_predictions")
    op.drop_index("ix_risk_predictions_order_created", table_name="risk_predictions")
    op.drop_table("risk_predictions")

    op.drop_index("ix_orders_status_created", table_name="orders")
    op.drop_index("ix_orders_rider_id", table_name="orders")
    op.drop_index("ix_orders_restaurant_id", table_name="orders")
    op.drop_index("ix_orders_customer_created", table_name="orders")
    op.drop_table("orders")

    op.drop_index("ix_policy_rules_active_delay", table_name="policy_rules")
    op.drop_table("policy_rules")

    op.drop_index("ix_riders_status_zone", table_name="riders")
    op.drop_table("riders")

    op.drop_index("ix_restaurants_cuisine_load", table_name="restaurants")
    op.drop_table("restaurants")
