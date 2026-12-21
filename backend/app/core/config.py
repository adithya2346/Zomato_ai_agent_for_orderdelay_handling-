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

    database_url: str = Field(
        ...,
        description="Async SQLAlchemy connection string (postgresql+asyncpg://...)",
    )

    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=20, ge=0, le=100)
    db_echo: bool = Field(default=False)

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
