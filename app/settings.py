"""Application settings, read from environment variables and the .env file.

Code reads settings through get_settings(), which builds them once and caches them.
Tests change a value with monkeypatch.setenv(...) and then call get_settings.cache_clear().
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # extra="ignore": .env also holds values for other tools (for example POSTGRES_PASSWORD
    # for docker compose); they are not settings of this application.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str
    test_database_url: str | None = None
    policy_path: Path = Path("config/policy.yaml")
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
