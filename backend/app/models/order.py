from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.audit_log import AgentAuditLog
    from app.models.complaint import Complaint
    from app.models.notification import Notification
    from app.models.prediction import RiskPrediction
    from app.models.resolution import Resolution
    from app.models.restaurant import Restaurant
    from app.models.rider import Rider
    from app.models.rider_alert import RiderAlert


class Order(Base):
    """Customer food delivery order with environmental and SLA telemetry."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("order_total >= 0", name="ck_orders_total_nonneg"),
        CheckConstraint("item_count >= 1", name="ck_orders_item_count_positive"),
        CheckConstraint("distance_km > 0", name="ck_orders_distance_positive"),
        CheckConstraint("traffic_level >= 1 AND traffic_level <= 5", name="ck_orders_traffic_range"),
        CheckConstraint("promised_time_mins > 0", name="ck_orders_promised_positive"),
        CheckConstraint("elapsed_mins >= 0", name="ck_orders_elapsed_nonneg"),
        CheckConstraint(
            "weather_condition IN ('clear', 'cloudy', 'rain', 'heavy_rain', 'storm')",
            name="ck_orders_valid_weather",
        ),
        CheckConstraint(
            "status IN ('placed', 'preparing', 'picked_up', 'in_transit', 'delayed', 'delivered', 'cancelled')",
            name="ck_orders_valid_status",
        ),
        CheckConstraint(
            "customer_membership_tier IN ('standard', 'silver', 'gold')",
            name="ck_orders_valid_membership_tier",
        ),
        Index("ix_orders_status_created", "status", "created_at"),
        Index("ix_orders_customer_created", "customer_id", "created_at"),
        Index("ix_orders_restaurant_id", "restaurant_id"),
        Index("ix_orders_rider_id", "rider_id"),
        # Phase 9.2: supports the global "most recent orders first" sort used by the
        # dashboard and the default order list (previously a full scan + sort).
        Index("ix_orders_created_at", text("created_at DESC")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    customer_id: Mapped[str] = mapped_column(String(64), nullable=False)
    customer_membership_tier: Mapped[str] = mapped_column(
        String(20), nullable=False, default="standard"
    )
    is_gold_member: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    restaurant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("restaurants.id", ondelete="RESTRICT"), nullable=False
    )
    rider_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("riders.id", ondelete="SET NULL"), nullable=True
    )
    order_total: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    item_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    traffic_level: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    weather_condition: Mapped[str] = mapped_column(String(30), nullable=False, default="clear")
    promised_time_mins: Mapped[int] = mapped_column(Integer, nullable=False, default=35)
    elapsed_mins: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="placed")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    restaurant: Mapped["Restaurant"] = relationship("Restaurant", back_populates="orders")
    rider: Mapped["Rider | None"] = relationship("Rider", back_populates="orders")
    predictions: Mapped[list["RiskPrediction"]] = relationship(
        "RiskPrediction", back_populates="order", cascade="all, delete-orphan"
    )
    complaints: Mapped[list["Complaint"]] = relationship(
        "Complaint", back_populates="order", cascade="all, delete-orphan"
    )
    resolution: Mapped["Resolution | None"] = relationship(
        "Resolution", back_populates="order", uselist=False, cascade="all, delete-orphan"
    )
    notifications: Mapped[list["Notification"]] = relationship(
        "Notification", back_populates="order", cascade="all, delete-orphan"
    )
    rider_alerts: Mapped[list["RiderAlert"]] = relationship(
        "RiderAlert", back_populates="order", cascade="all, delete-orphan"
    )
    audit_logs: Mapped[list["AgentAuditLog"]] = relationship(
        "AgentAuditLog", back_populates="order", cascade="all, delete-orphan"
    )
