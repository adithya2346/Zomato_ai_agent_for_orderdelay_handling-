from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="Zomato OrderPulse")
    app_env: str = Field(default="development")
    debug: bool = Field(default=False)
    api_v1_prefix: str = Field(default="/api/v1")

    # Phase 9.9: API hardening / observability. Origins are a comma-separated list so
    # they can be supplied as a plain env var (set the deployed frontend URL in prod).
    cors_allow_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173"
    )
    max_request_body_bytes: int = Field(default=1_000_000, ge=0)
    rate_limit_enabled: bool = Field(default=True)
    rate_limit_per_minute: int = Field(default=6000, ge=1)
    auth_rate_limit_per_minute: int = Field(default=20, ge=1)
    request_id_header: str = Field(default="X-Request-ID")

    database_url: str = Field(
        ...,
        description="Async SQLAlchemy connection string (postgresql+asyncpg://...)",
    )

    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=20, ge=0, le=100)
    # Phase 9.8: hard ceilings so a saturated pool or a runaway query fails fast
    # instead of pinning a connection (Phase 9.6 traced the worst tail latency to
    # connection starvation under load).
    db_pool_timeout_seconds: float = Field(default=10.0, gt=0.0, le=120.0)
    db_pool_recycle_seconds: int = Field(default=1800, ge=-1, le=86400)
    db_statement_timeout_ms: int = Field(default=30000, ge=0, le=600000)
    db_idle_tx_timeout_ms: int = Field(default=60000, ge=0, le=600000)
    db_echo: bool = Field(default=False)
    # Phase 10.0: managed-PostgreSQL connectivity. Neon's pooled (PgBouncer)
    # endpoint runs in transaction mode and must not use asyncpg's server-side
    # prepared-statement cache, so set DB_STATEMENT_CACHE_SIZE=0 for that
    # endpoint. It must reach asyncpg as an int; a URL query value would arrive
    # as a string, which asyncpg rejects. -1 keeps the asyncpg default.
    db_statement_cache_size: int = Field(default=-1, ge=-1)

    # Phase 9.8: bounded worker pool for CPU-bound PyTorch inference. Keeps the
    # async event loop free while capping simultaneous inference calls so CPUs are
    # not oversubscribed.
    ml_inference_max_workers: int = Field(default=2, ge=1, le=32)

    daily_refund_limit_inr: float = Field(default=5000.0, ge=0.0)
    max_per_order_refund_inr: float = Field(default=1000.0, ge=0.0)

    llm_provider: str = Field(default="openai")
    llm_model: str = Field(default="gpt-4o-mini")
    llm_api_key: str = Field(default="")
    openai_api_key: str = Field(default="")
    llm_base_url: str = Field(default="")
    llm_timeout_seconds: float = Field(default=15.0, gt=0.0)

    # Authentication / JWT (Phase 8). The secret must be supplied via the environment;
    # the empty default keeps local/test startup working until token flows land in 8.2.
    jwt_secret_key: str = Field(default="")
    jwt_algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=60, ge=1)
    refresh_token_expire_days: int = Field(default=7, ge=1)

    # Initial operator provisioning (Phase 8.5). Credentials are read from the
    # environment only; an empty value skips that account, and nothing is hardcoded.
    seed_admin_email: str = Field(default="")
    seed_admin_password: str = Field(default="")
    seed_operations_email: str = Field(default="")
    seed_operations_password: str = Field(default="")


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
