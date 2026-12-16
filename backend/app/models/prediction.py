from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.order import Order


class RiskPrediction(Base):
    """PyTorch delivery delay and SLA breach probability predictions."""

    __tablename__ = "risk_predictions"
    __table_args__ = (
        CheckConstraint("predicted_delay_mins >= 0", name="ck_predictions_delay_nonneg"),
        CheckConstraint(
            "sla_breach_prob >= 0.0 AND sla_breach_prob <= 1.0",
            name="ck_predictions_prob_range",
        ),
        CheckConstraint(
            "risk_tier IN ('low', 'medium', 'high', 'critical')",
            name="ck_predictions_valid_tier",
        ),
        Index("ix_risk_predictions_order_created", "order_id", "created_at"),
        Index("ix_risk_predictions_tier", "risk_tier"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    predicted_delay_mins: Mapped[float] = mapped_column(Float, nullable=False)
    sla_breach_prob: Mapped[float] = mapped_column(Float, nullable=False)
    risk_tier: Mapped[str] = mapped_column(String(20), nullable=False)
    top_factors: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    model_version: Mapped[str] = mapped_column(String(40), nullable=False, default="v1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    order: Mapped["Order"] = relationship("Order", back_populates="predictions")
