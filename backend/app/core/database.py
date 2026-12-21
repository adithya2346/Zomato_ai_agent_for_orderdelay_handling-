from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import Settings, get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy 2.0 ORM models."""


def _connect_args(settings: Settings) -> dict[str, Any]:
    """Per-dialect connection arguments (Phase 9.8).

    For PostgreSQL we set a server-side ``statement_timeout`` and
    ``idle_in_transaction_session_timeout`` so a slow or abandoned query cannot pin
    a pooled connection indefinitely, plus a matching asyncpg ``command_timeout``.
    Other dialects simply receive no extra arguments.
    """
    if not settings.database_url.startswith("postgresql"):
        return {}
    connect_args: dict[str, Any] = {
        "server_settings": {
            "application_name": settings.app_name,
            "statement_timeout": str(settings.db_statement_timeout_ms),
            "idle_in_transaction_session_timeout": str(settings.db_idle_tx_timeout_ms),
        }
    }
    if settings.db_statement_timeout_ms > 0:
        connect_args["command_timeout"] = settings.db_statement_timeout_ms / 1000.0
    # Phase 10.0: disable the server-side prepared-statement cache (int, not a URL
    # string) when the deployment sits behind a transaction-pooling proxy such as
    # Neon's PgBouncer endpoint.
    if settings.db_statement_cache_size >= 0:
        connect_args["statement_cache_size"] = settings.db_statement_cache_size
    return connect_args


def _create_engine() -> AsyncEngine:
    settings = get_settings()
    return create_async_engine(
        settings.database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout_seconds,
        pool_recycle=settings.db_pool_recycle_seconds,
        pool_pre_ping=True,
        connect_args=_connect_args(settings),
    )


engine: AsyncEngine = _create_engine()

AsyncSessionLocal: async_sessionmaker[AsyncSession] = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async database session for FastAPI dependency injection."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def check_database_connection() -> bool:
    """Verify PostgreSQL connectivity with a lightweight SELECT 1 query."""
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    return True
