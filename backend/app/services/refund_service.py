from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from decimal import Decimal

from app.models.resolution import Resolution

logger = logging.getLogger(__name__)


class DuplicateTransactionError(RuntimeError):
    """Raised when attempting to process a duplicate financial transaction."""


@dataclass
class RefundTransactionResult:
    """Simulated refund and credit transaction result."""

    transaction_ref: str
    refund_amount: Decimal
    credit_amount: Decimal
    status: str


class SimulatedRefundService:
    """Simulated refund and Gold credit processor (no external payment gateway)."""

    def process_refund(
        self,
        resolution: Resolution,
        refund_amount: Decimal,
        credit_amount: Decimal = Decimal("0.00"),
    ) -> RefundTransactionResult:
        if resolution.transaction_ref is not None:
            raise DuplicateTransactionError(
                f"Order {resolution.order_id} already has transaction {resolution.transaction_ref}."
            )

        if refund_amount < Decimal("0.00") or credit_amount < Decimal("0.00"):
            raise ValueError("Refund and credit amounts must be non-negative.")

        if refund_amount == Decimal("0.00") and credit_amount == Decimal("0.00"):
            raise ValueError("At least one of refund_amount or credit_amount must be positive.")

        tx_ref = f"SIM-TXN-{resolution.order_id}-{uuid.uuid4().hex[:8].upper()}"
        logger.info(
            "Simulated refund processed: order_id=%s tx_ref=%s refund=INR %s credit=INR %s",
            resolution.order_id,
            tx_ref,
            refund_amount,
            credit_amount,
        )
        return RefundTransactionResult(
            transaction_ref=tx_ref,
            refund_amount=refund_amount,
            credit_amount=credit_amount,
            status="simulated_settled",
        )


refund_service = SimulatedRefundService()
