from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, Float, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.order import Order


class Restaurant(Base):
    """Restaurant partner and live kitchen capacity telemetry."""

    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("avg_prep_time_mins > 0", name="ck_restaurants_avg_prep_positive"),
        CheckConstraint(
            "current_kitchen_load >= 0.0 AND current_kitchen_load <= 1.0",
            name="ck_restaurants_kitchen_load_range",
        ),
        CheckConstraint("active_orders_count >= 0", name="ck_restaurants_active_orders_nonneg"),
        CheckConstraint("rating >= 0.0 AND rating <= 5.0", name="ck_restaurants_rating_range"),
        Index("ix_restaurants_cuisine_load", "cuisine_type", "current_kitchen_load"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    cuisine_type: Mapped[str] = mapped_column(String(80), nullable=False)
    city_zone: Mapped[str] = mapped_column(String(80), nullable=False)
    avg_prep_time_mins: Mapped[float] = mapped_column(Float, nullable=False, default=18.0)
    current_kitchen_load: Mapped[float] = mapped_column(Float, nullable=False, default=0.35)
    active_orders_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rating: Mapped[float] = mapped_column(Float, nullable=False, default=4.2)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    orders: Mapped[list["Order"]] = relationship("Order", back_populates="restaurant")
