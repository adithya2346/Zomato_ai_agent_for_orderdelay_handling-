from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.order import Order
    from app.models.rider import Rider


class RiderAlert(Base):
    """Simulated rider re-routing and priority dispatch alerts."""

    __tablename__ = "rider_alerts"
    __table_args__ = (
        CheckConstraint(
            "alert_type IN ('reroute', 'priority_pickup', 'traffic_warning', 'delay_mitigation')",
            name="ck_rider_alerts_valid_type",
        ),
        CheckConstraint(
            "status IN ('dispatched', 'acknowledged', 'expired')",
            name="ck_rider_alerts_valid_status",
        ),
        CheckConstraint(
            "urgency IN ('low', 'medium', 'high', 'critical')",
            name="ck_rider_alerts_valid_urgency",
        ),
        Index("ix_rider_alerts_rider_created", "rider_id", "created_at"),
        Index("ix_rider_alerts_order_id", "order_id"),
        # Phase 9.2: supports the dashboard's global "latest rider alerts" feed.
        Index("ix_rider_alerts_created_at", text("created_at DESC")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rider_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("riders.id", ondelete="CASCADE"), nullable=False
    )
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    alert_type: Mapped[str] = mapped_column(String(40), nullable=False, default="reroute")
    urgency: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    suggested_action: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="dispatched")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    rider: Mapped["Rider"] = relationship("Rider", back_populates="alerts")
    order: Mapped["Order"] = relationship("Order", back_populates="rider_alerts")
