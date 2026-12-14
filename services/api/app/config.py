"""Runtime configuration from environment variables (pydantic-settings)."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: Literal["local", "test", "staging", "production"] = "local"
    database_url: str = "postgresql+asyncpg://asli:asli@localhost:5432/aslitotal"
    redis_url: str = "redis://localhost:6379/0"
    log_level: str = "INFO"
    # Shared secret for admin endpoints until real admin auth lands (Prompt 16).
    admin_api_token: str = ""
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:8081"]

    # Data sources (Prompt 5). The runner also honours SOURCES_KILL_SWITCH=1.
    price_adapter: str = "mock"  # adapter used by refresh_golden_prices
    provider_base_url: str = ""
    provider_api_key: str = ""
    provider_mapping_path: str = "provider_mapping.yaml"
    refresh_min_age_minutes: int = 60


@lru_cache
def get_settings() -> Settings:
    return Settings()
