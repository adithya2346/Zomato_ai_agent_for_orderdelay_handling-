import logging
from datetime import UTC, datetime

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.database import check_database_connection
from app.schemas.health import HealthResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service and database health check",
)
async def health_check() -> HealthResponse | JSONResponse:
    """Verify API responsiveness and live PostgreSQL connectivity."""
    settings = get_settings()
    try:
        await check_database_connection()
        return HealthResponse(
            status="healthy",
            app_name=settings.app_name,
            environment=settings.app_env,
            database="connected",
            timestamp=datetime.now(UTC),
        )
    except Exception:
        logger.exception("Database health check failed")
        payload = HealthResponse(
            status="unhealthy",
            app_name=settings.app_name,
            environment=settings.app_env,
            database="disconnected",
            timestamp=datetime.now(UTC),
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(mode="json"),
        )
