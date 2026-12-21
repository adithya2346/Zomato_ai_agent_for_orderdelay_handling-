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
    from app.models.resolution import Resolution


class Escalation(Base):
    """Human-in-the-loop escalation queue for complex or policy-blocked orders."""

    __tablename__ = "escalations"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('pending', 'approved', 'modified', 'rejected')",
            name="ck_escalations_valid_decision",
        ),
        Index("ix_escalations_decision_created", "decision", "created_at"),
        Index("ix_escalations_order_id", "order_id"),
        # Phase 9.2: supports the default "newest first" escalation queue ordering.
        Index("ix_escalations_created_at", text("created_at DESC")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    resolution_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("resolutions.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    assigned_to: Mapped[str | None] = mapped_column(String(120), nullable=True)
    decision: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    resolution: Mapped["Resolution"] = relationship("Resolution", back_populates="escalation")
