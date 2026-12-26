"""Application settings, read from environment variables and the .env file.

Code reads settings through get_settings(), which builds them once and caches them.
Tests change a value with monkeypatch.setenv(...) and then call get_settings.cache_clear().
"""

import re
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # extra="ignore": .env also holds values for other tools (for example POSTGRES_PASSWORD
    # for docker compose); they are not settings of this application.
    # hide_input_in_errors: a refused value may be a secret, so it never appears in the message.
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    database_url: str
    test_database_url: str | None = None
    policy_path: Path = Path("config/policy.yaml")
    log_level: str = "INFO"
    # Demo officers and their own keys, as JSON: {"officer-a": "...", "officer-b": "..."}.
    # Without any officer, every officer request is refused.
    officer_keys: dict[str, SecretStr] = {}

    @field_validator("officer_keys")
    @classmethod
    def validate_officer_keys(cls, officer_keys: dict[str, SecretStr]) -> dict[str, SecretStr]:
        keys = [key.get_secret_value() for key in officer_keys.values()]
        if not all(_OFFICER_ID.fullmatch(officer_id) for officer_id in officer_keys):
            raise ValueError(
                "an officer identity must be 1 to 50 lowercase letters, digits, or dashes"
            )
        if any(len(key) < _MIN_OFFICER_KEY_LENGTH for key in keys):
            raise ValueError("an officer key must have at least 16 characters")
        if len(set(keys)) != len(keys):
            # Two officers with one key would let one person act as both (four-eyes rule).
            raise ValueError("every officer needs a different key")
        return officer_keys


_OFFICER_ID = re.compile(r"[a-z0-9-]{1,50}")
_MIN_OFFICER_KEY_LENGTH = 16


@lru_cache
def get_settings() -> Settings:
    return Settings()
