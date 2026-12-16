from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, Float, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.order import Order
    from app.models.rider_alert import RiderAlert


class Rider(Base):
    """Delivery partner status, location, and capacity telemetry."""

    __tablename__ = "riders"
    __table_args__ = (
        CheckConstraint("avg_speed_kmh > 0", name="ck_riders_avg_speed_positive"),
        CheckConstraint("active_deliveries >= 0", name="ck_riders_active_deliveries_nonneg"),
        CheckConstraint(
            "status IN ('available', 'assigned', 'in_transit', 'offline')",
            name="ck_riders_valid_status",
        ),
        CheckConstraint(
            "vehicle_type IN ('bike', 'scooter', 'ev_bike', 'bicycle')",
            name="ck_riders_valid_vehicle",
        ),
        Index("ix_riders_status_zone", "status", "active_deliveries"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    vehicle_type: Mapped[str] = mapped_column(String(30), nullable=False, default="bike")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="available")
    current_lat: Mapped[float] = mapped_column(Float, nullable=False)
    current_lng: Mapped[float] = mapped_column(Float, nullable=False)
    avg_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False, default=24.0)
    active_deliveries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    orders: Mapped[list["Order"]] = relationship("Order", back_populates="rider")
    alerts: Mapped[list["RiderAlert"]] = relationship("RiderAlert", back_populates="rider")
