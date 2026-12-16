from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.escalation import Escalation
    from app.models.order import Order


class Resolution(Base):
    """Order resolution decision with unique order_id lock to prevent duplicate refunds."""

    __tablename__ = "resolutions"
    __table_args__ = (
        CheckConstraint("refund_amount >= 0", name="ck_resolutions_refund_nonneg"),
        CheckConstraint("credit_amount >= 0", name="ck_resolutions_credit_nonneg"),
        CheckConstraint(
            "proposed_action IN ('notify_only', 'reroute_rider', 'voucher', 'partial_refund', 'full_refund', 'escalate_human')",
            name="ck_resolutions_valid_proposed_action",
        ),
        CheckConstraint(
            "approved_action IN ('notify_only', 'reroute_rider', 'voucher', 'partial_refund', 'full_refund', 'escalate_human', 'rejected')",
            name="ck_resolutions_valid_approved_action",
        ),
        CheckConstraint(
            "status IN ('pending_validation', 'executed', 'escalated', 'rejected')",
            name="ck_resolutions_valid_status",
        ),
        Index("ix_resolutions_status_executed", "status", "executed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    proposed_action: Mapped[str] = mapped_column(String(40), nullable=False)
    approved_action: Mapped[str] = mapped_column(String(40), nullable=False)
    refund_amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    credit_amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    transaction_ref: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    policy_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending_validation")
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    order: Mapped["Order"] = relationship("Order", back_populates="resolution")
    escalation: Mapped["Escalation | None"] = relationship(
        "Escalation", back_populates="resolution", uselist=False, cascade="all, delete-orphan"
    )
