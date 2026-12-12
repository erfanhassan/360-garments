from functools import lru_cache
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "360° Garments Factory Executive Dashboard API"
    APP_VERSION: str = "1.0.0"
    API_V1_PREFIX: str = "/api/v1"

    # PostgreSQL primary, SQLite fallback for local dev
    DATABASE_URL: str = "sqlite:///./garments360_dev.db"

    # Auth & Encryption
    SECRET_KEY: str = "dev-secret-key-change-in-production-garments360-2026"
    ENCRYPTION_KEY: str = "dev-encryption-seed-change-in-production-garments360"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    # CORS
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000,http://frontend:3000"

    # Redis (optional cache / distributed lock for multi-worker scheduler)
    REDIS_URL: str = "redis://localhost:6379/0"

    # External SQL read-only safety defaults
    SQL_CONNECT_TIMEOUT_SECONDS: int = 10
    SQL_QUERY_TIMEOUT_SECONDS: int = 30
    SQL_MAX_INTROSPECT_ROWS: int = 5
    SQL_MAX_SYNC_ROWS: int = 50000

    # Optional AI / Vision API keys (Multi-provider LLM Adapter: gemini, anthropic, openai)
    AI_PROVIDER: str = "auto"  # auto | gemini | anthropic | openai | deterministic
    AI_MODEL: str = ""
    GEMINI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    OPENAI_API_KEY: str = ""

    # Background Folder/SFTP/Cloud Sync Scheduler
    SCHEDULER_ENABLED: bool = True
    DEFAULT_SYNC_INTERVAL_MINUTES: int = 15

    # Local storage for archives / OCR uploads
    STORAGE_DIR: str = "./storage"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
