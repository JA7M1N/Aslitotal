from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "local"
    redis_url: str = "redis://localhost:6379/0"
    database_url: str = "postgresql+asyncpg://asli:asli@localhost:5432/aslitotal"


@lru_cache
def get_config() -> WorkerConfig:
    return WorkerConfig()
