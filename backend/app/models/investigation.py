from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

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
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.order import Order


class OrderInvestigation(Base):
    """Persisted AI investigation findings and policy-validated recommendations."""

    __tablename__ = "order_investigations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('completed', 'escalated', 'failed')",
            name="ck_investigations_valid_status",
        ),
        CheckConstraint(
            "risk_level IN ('low', 'medium', 'high', 'critical')",
            name="ck_investigations_valid_risk_level",
        ),
        CheckConstraint(
            "confidence_score >= 0.0 AND confidence_score <= 1.0",
            name="ck_investigations_confidence_range",
        ),
        CheckConstraint(
            "recommended_refund_amount >= 0", name="ck_investigations_refund_nonneg"
        ),
        CheckConstraint(
            "recommended_credit_amount >= 0", name="ck_investigations_credit_nonneg"
        ),
        Index("ix_order_investigations_order_created", "order_id", "created_at"),
        Index("ix_order_investigations_status", "status"),
        # Phase 9.2: supports the default "newest first" investigations listing.
        Index("ix_order_investigations_created_at", text("created_at DESC")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    complaint_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("complaints.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="completed")
    investigation_summary: Mapped[str] = mapped_column(Text, nullable=False)
    identified_issue: Mapped[str] = mapped_column(String(120), nullable=False)
    supporting_evidence: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False)
    recommended_action: Mapped[str] = mapped_column(String(40), nullable=False)
    recommended_refund_amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    recommended_credit_amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    requires_human_escalation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    policy_validated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    policy_outcome: Mapped[str] = mapped_column(String(60), nullable=False)
    policy_reason: Mapped[str] = mapped_column(Text, nullable=False)
    llm_provider_used: Mapped[str] = mapped_column(String(40), nullable=False)
    used_fallback: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    order: Mapped["Order"] = relationship("Order")
