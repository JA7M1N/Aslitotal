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

    # Screenshot ingestion (Prompt 6). S3-compatible object storage (RustFS locally).
    s3_endpoint_url: str = "http://localhost:9000"
    s3_public_endpoint_url: str = ""  # URL the phone uses, if different (e.g. LAN IP)
    s3_bucket: str = "asli-screenshots"
    s3_region: str = "ap-south-1"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    image_retention_days: int = 7
    upload_url_ttl_seconds: int = 900
    contributions_per_day: int = 20  # per user, rolling 24 h
    # Push via Expo; off by default (pushes are logged instead).
    push_enabled: bool = False
    expo_access_token: str = ""
    # Public link the household invite token is appended to.
    invite_base_url: str = "https://aslitotal.app/join"
    parser_llm_fallback: bool = False  # PARSER_LLM_FALLBACK=1; needs ANTHROPIC_API_KEY
    # Fee rules (Prompt 8): publish new packages/fee-rules configs when the API starts.
    load_fee_rules_on_startup: bool = True

    # Auth (Prompt 10): Google ID token -> our JWTs. JWT_SECRET must be set outside local/test.
    jwt_secret: str = "dev-only-insecure-secret-change-me-0123456789"
    jwt_access_ttl_minutes: int = 15
    jwt_refresh_ttl_days: int = 30
    google_client_ids: list[str] = []  # OAuth client ids (Android + web) accepted as audience

    # Compare (Prompt 10)
    compare_rate_limit_per_min: int = 30
    compare_cache_seconds: int = 300
    compare_refresh_wait_seconds: float = 1.5


@lru_cache
def get_settings() -> Settings:
    return Settings()
