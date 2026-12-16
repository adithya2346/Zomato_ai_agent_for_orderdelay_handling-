from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.rider_alert import RiderAlert

logger = logging.getLogger(__name__)


class SimulatedRiderAlertService:
    """Simulated rider alert and re-routing dispatcher."""

    async def send_alert(
        self,
        session: AsyncSession,
        rider_id: int,
        order_id: int,
        urgency: str,
        reason: str,
        suggested_action: str,
        alert_type: str = "reroute",
    ) -> RiderAlert:
        alert = RiderAlert(
            rider_id=rider_id,
            order_id=order_id,
            alert_type=alert_type,
            urgency=urgency,
            reason=reason,
            suggested_action=suggested_action,
            status="dispatched",
        )
        session.add(alert)
        await session.flush()
        logger.info(
            "Simulated rider alert dispatched: order_id=%s rider_id=%s urgency=%s",
            order_id,
            rider_id,
            urgency,
        )
        return alert


rider_alert_service = SimulatedRiderAlertService()
