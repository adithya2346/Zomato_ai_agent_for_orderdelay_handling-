import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.router import api_router
from app.core.concurrency import shutdown_inference_executor
from app.core.config import get_settings
from app.core.database import engine
from app.core.logging import configure_logging
from app.services.prediction_service import ModelNotLoadedError, prediction_service

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Manage application startup and clean database engine disposal."""
    settings = get_settings()
    configure_logging("DEBUG" if settings.debug else "INFO")
    logger.info("Starting %s (%s)", settings.app_name, settings.app_env)
    try:
        prediction_service.load()
    except ModelNotLoadedError:
        logger.warning("ML prediction artifacts not found at startup; /predictions endpoints will return 503 until trained.")
    yield
    shutdown_inference_executor()
    await engine.dispose()
    logger.info("Shutting down %s", settings.app_name)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="Delivery Risk Intelligence & Autonomous Order-Resolution Agent",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server error: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Internal server error"},
        )

    app.include_router(api_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
