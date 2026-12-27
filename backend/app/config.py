from __future__ import annotations

from pathlib import Path
from typing import List
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Twiggy Genie API"
    APP_VERSION: str = "2.0.0"
    APP_ENV: str = "development"  # development | test | staging | production
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str = f"sqlite:///{(BACKEND_DIR / 'twiggy_genie.db').as_posix()}"
    DB_POOL_SIZE: int = 32
    DB_MAX_OVERFLOW: int = 68
    DB_POOL_TIMEOUT: int = 10
    DB_POOL_RECYCLE: int = 1800

    REDIS_URL: str = ""
    REDIS_MAX_CONNECTIONS: int = 64
    MAX_IN_FLIGHT_REQUESTS: int = 160
    WEB_CONCURRENCY: int = 1
    CACHE_TTL_SEARCH_SECONDS: int = 120
    CACHE_TTL_MENU_SECONDS: int = 120
    CACHE_TTL_PROVENANCE_SECONDS: int = 300

    JWT_SECRET: str = "dev-only-change-me-twiggy-genie-jwt-secret-key-2026"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440

    CONFIRMATION_HMAC_SECRET: str = "dev-only-change-me-twiggy-genie-hmac-secret-2026"
    CONFIRMATION_TTL_SECONDS: int = 600
    HIGH_VALUE_ORDER_THRESHOLD: int = 2000

    # Commerce Integrations & Pricing
    RESTAURANT_ADAPTER: str = "dataset_catalog"
    DELIVERY_ADAPTER: str = "geo_haversine"
    PAYMENT_PROVIDER: str = "local_sandbox"  # local_sandbox | stripe_test | razorpay_test
    STRIPE_SECRET_KEY: str = ""
    STRIPE_WEBHOOK_SECRET: str = ""
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""
    LOCAL_WEBHOOK_SECRET: str = "dev-only-webhook-signing-secret-2026"
    TAX_RATE_PERCENT: float = 5.0

    # Rate Limiting
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_PER_MINUTE: int = 240
    AUTH_RATE_LIMIT_PER_MINUTE: int = 90

    # Data Retention
    AUDIT_RETENTION_DAYS: int = 90
    UNCONSUMED_CONFIRMATION_RETENTION_HOURS: int = 24

    # LLM Provider Configuration
    LLM_PROVIDER: str = "auto"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.1-flash-lite-preview"

    SIMULATOR_ENABLED: bool = True
    SIMULATOR_TICK_SECONDS: float = 4.0

    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    DATASET_DIR: str = str(ROOT_DIR / "dataset")
    REPORTS_DIR: str = str(ROOT_DIR / "eval" / "reports")
    DOCS_DIR: str = str(ROOT_DIR / "docs")

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")

    @model_validator(mode="after")
    def _normalize_database_url(self) -> "Settings":
        url = (self.DATABASE_URL or "").strip()
        if url.startswith("postgres://"):
            self.DATABASE_URL = "postgresql+psycopg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            self.DATABASE_URL = "postgresql+psycopg://" + url[len("postgresql://") :]
        return self

    def validate_runtime_secrets(self) -> None:
        """Fail closed in staging/production when default dev secrets are still configured."""
        if self.APP_ENV.lower() in {"staging", "production"}:
            for name, val in [
                ("JWT_SECRET", self.JWT_SECRET),
                ("CONFIRMATION_HMAC_SECRET", self.CONFIRMATION_HMAC_SECRET),
                ("LOCAL_WEBHOOK_SECRET", self.LOCAL_WEBHOOK_SECRET),
            ]:
                if "dev-only" in val or len(val) < 32:
                    raise RuntimeError(
                        f"Unsafe default or short secret for {name} in APP_ENV={self.APP_ENV}. "
                        "Configure a >=32 character secret via environment variables."
                    )


settings = Settings()
