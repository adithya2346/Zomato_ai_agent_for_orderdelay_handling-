from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import Notification

logger = logging.getLogger(__name__)


class SimulatedNotificationService:
    """Simulated customer SMS/email/push/in-app notification dispatcher."""

    async def send_notification(
        self,
        session: AsyncSession,
        order_id: int,
        recipient_id: str,
        message: str,
        channel: str = "push",
    ) -> Notification:
        notification = Notification(
            order_id=order_id,
            channel=channel,
            recipient_id=recipient_id,
            message=message,
            status="sent",
        )
        session.add(notification)
        await session.flush()
        logger.info(
            "Simulated notification sent: order_id=%s channel=%s recipient=%s",
            order_id,
            channel,
            recipient_id,
        )
        return notification


notification_service = SimulatedNotificationService()
