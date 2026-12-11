"""Runtime settings loaded from environment variables."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings with safe local defaults."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = Field(
        default="sqlite+aiosqlite:///./dealtruth_dev.db",
        description="SQLAlchemy database URL (PostgreSQL 16 in Docker, SQLite for dev/tests)",
    )
    ext_ingest_token: str = Field(
        default="dev-local-ingest-token",
        description="Bearer token required by Chrome Extension ingestion endpoints",
    )
    cors_allowed_origins: str = Field(
        default="http://127.0.0.1:5173,http://localhost:5173",
        description="Comma-separated allowed CORS origins",
    )
    telegram_bot_token: str = Field(default="")
    telegram_chat_id: str = Field(default="")
    telegram_auto_broadcast: bool = Field(default=False)
    accesstrade_api_key: str = Field(default="")
    accesstrade_pub_id: str = Field(default="")
    accesstrade_sync_hours: int = Field(default=2, ge=1, le=24)
    shopee_aff_app_id: str = Field(default="")
    shopee_aff_secret: str = Field(default="")
    public_base_url: str = Field(default="")
    tz: str = Field(default="Asia/Ho_Chi_Minh")
    worker_regular_hours: int = Field(default=6, ge=1, le=24)
    worker_min_request_interval_sec: float = Field(default=2.5, ge=1.0, le=30.0)
    alert_cooldown_hours: int = Field(default=6, ge=1, le=48)

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]

    @property
    def shopee_direct_configured(self) -> bool:
        return bool(self.shopee_aff_app_id.strip() and self.shopee_aff_secret.strip())

    @property
    def fixed_domain_configured(self) -> bool:
        raw = self.public_base_url.strip().lower()
        if not raw.startswith(("http://", "https://")):
            return False
        return not any(tmp in raw for tmp in ("trycloudflare.com", "localhost", "127.0.0.1"))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
