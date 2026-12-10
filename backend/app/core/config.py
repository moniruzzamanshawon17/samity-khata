from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    APP_NAME: str = "Samity Khata"
    DEBUG: bool = False
    APP_ENV: str = "development"

    # Database (compose sets DB_HOST=db and DB_PORT=5432 inside Docker)
    DB_HOST: str = "localhost"
    DB_PORT: int = 5433
    DB_USER: str = Field(min_length=1)
    DB_PASSWORD: SecretStr = Field(min_length=1)
    DB_NAME: str = Field(min_length=1)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def DATABASE_URL(self) -> str:
        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.DB_USER,
            password=self.DB_PASSWORD.get_secret_value(),
            host=self.DB_HOST,
            port=self.DB_PORT,
            database=self.DB_NAME,
        ).render_as_string(hide_password=False)

    # Auth (required)
    JWT_SECRET: str = Field(min_length=32)
    JWT_EXPIRE_MINUTES: int = 15  # short-lived; the refresh cookie renews it
    REFRESH_TOKEN_DAYS: int = 14
    PASSWORD_RESET_MINUTES: int = 30
    # The refresh cookie. Secure needs HTTPS, so turn it off only for local http.
    COOKIE_SECURE: bool = True
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"

    # Browser origins allowed to call the API with credentials (comma-separated).
    # Empty = same-origin only (the frontend proxies /api).
    CORS_ORIGINS: str = ""
    # Where links in emails and SMS point (password reset, payment pages).
    FRONTEND_URL: str = "http://localhost:5173"

    # Abuse protection (in-memory per instance; see app/core/ratelimit.py)
    RATE_LIMIT_ENABLED: bool = True

    # Outgoing email and SMS: "console" logs the message (development).
    EMAIL_BACKEND: Literal["console", "smtp"] = "console"
    EMAIL_FROM: str = "Samity Khata <no-reply@samitykhata.app>"
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USER: str | None = None
    SMTP_PASSWORD: SecretStr | None = None
    SMS_BACKEND: Literal["console", "http"] = "console"
    SMS_API_URL: str | None = None  # a generic Bangladeshi SMS gateway (POST to, message)
    SMS_API_KEY: SecretStr | None = None
    SMS_SENDER_ID: str | None = None

    # Online instalment payments. "fake" opens a test checkout page (wallet, OTP,
    # PIN; no real money) for dev and demos; "bkash" needs merchant credentials.
    PAYMENT_PROVIDER: Literal["fake", "bkash"] = "fake"
    # A payment nobody approved within this many minutes is marked expired by
    # scripts/reconcile_payments.py (nothing was taken from the member).
    PAYMENT_EXPIRE_MINUTES: int = Field(30, ge=5)
    # Public URL of this API, for the provider's redirect back to /payments/callback.
    API_PUBLIC_URL: str = "http://localhost:8002"
    BKASH_BASE_URL: str = "https://tokenized.sandbox.bka.sh"
    BKASH_APP_KEY: str | None = None
    BKASH_APP_SECRET: SecretStr | None = None
    BKASH_USERNAME: str | None = None
    BKASH_PASSWORD: SecretStr | None = None

    # Error tracking (optional)
    SENTRY_DSN: str | None = None

    # Chat model (optional: POST /chat returns 503 until both are set)
    LLM_API_KEY: str | None = None
    LLM_MODEL: str | None = None
    LLM_MAX_TOOL_STEPS: int = Field(default=6, ge=1, le=10)

    # MCP server
    MCP_USER_EMAIL: str | None = None  # HTTP uses the caller's token
    MCP_PUBLIC_URL: str = "http://localhost:8003"  # where clients reach the HTTP server

    # Embeddings (required)
    EMBEDDING_URL: str
    EMBEDDING_DIM: int = 384
    RAG_SIMILARITY_THRESHOLD: float = 0.35

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )




@lru_cache
def get_settings() -> Settings:
    return Settings()