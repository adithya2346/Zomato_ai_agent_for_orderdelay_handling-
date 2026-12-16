from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    Index,
    Integer,
    Numeric,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class PolicyRule(Base):
    """Configurable business rules governing refund eligibility and escalation caps."""

    __tablename__ = "policy_rules"
    __table_args__ = (
        CheckConstraint("min_delay_mins >= 0", name="ck_policy_min_delay_nonneg"),
        CheckConstraint(
            "refund_percent >= 0.0 AND refund_percent <= 100.0",
            name="ck_policy_refund_percent_range",
        ),
        CheckConstraint("max_refund_amount >= 0", name="ck_policy_max_refund_nonneg"),
        CheckConstraint("auto_approve_limit >= 0", name="ck_policy_auto_approve_nonneg"),
        CheckConstraint(
            "require_escalation_above >= 0", name="ck_policy_escalation_threshold_nonneg"
        ),
        CheckConstraint(
            "max_customer_refunds_30d >= 1", name="ck_policy_max_customer_refunds_positive"
        ),
        CheckConstraint(
            "gold_bonus_percent >= 0.0 AND gold_bonus_percent <= 50.0",
            name="ck_policy_gold_bonus_range",
        ),
        Index("ix_policy_rules_active_delay", "is_active", "min_delay_mins"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    complaint_category: Mapped[str] = mapped_column(
        String(60), nullable=False, default="delivery_delay"
    )
    min_delay_mins: Mapped[int] = mapped_column(Integer, nullable=False)
    refund_percent: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    gold_bonus_percent: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    max_refund_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    auto_approve_limit: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    require_escalation_above: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    max_customer_refunds_30d: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
