"""Application settings, read from environment variables and the .env file.

Code reads settings through get_settings(), which builds them once and caches them.
Tests change a value with monkeypatch.setenv(...) and then call get_settings.cache_clear().
"""

import re
import secrets
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The officers of the public demo, who sign in with one click (spec 007, FR-012).
DEMO_OFFICERS = {"officer-a": "Officer Demo A", "officer-b": "Officer Demo B"}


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
    # Signs the console's session cookie (spec 006). Without one, every start makes a new secret and
    # signs everybody out. Several instances of the app need the same one.
    session_secret: Annotated[SecretStr, Field(min_length=32)] | None = None

    # AI service (AGENTS.md section 6). Without a key, every application is referred to a human.
    groq_api_key: SecretStr | None = None
    llm_model: str = "openai/gpt-oss-120b"
    llm_effort: Literal["low", "medium", "high"] = "medium"
    llm_max_completion_tokens: Annotated[int, Field(ge=256)] = 2048

    # A small model that looks for instructions in the purpose (spec 005). It decides nothing.
    injection_check_model: str = "openai/gpt-oss-20b"
    injection_check_timeout_seconds: Annotated[float, Field(gt=0)] = 10
    ai_prices_path: Path = Path("config/ai_prices.yaml")

    # Limits of an agent run (spec 003). A step is one AI call. 0 runs means that none start here.
    agent_step_limit: Annotated[int, Field(ge=1)] = 15
    agent_time_limit_seconds: Annotated[float, Field(gt=0)] = 300
    agent_max_runs: Annotated[int, Field(ge=0)] = 2

    # Credit bureau (feature 002). Without a URL, it is started as a local program.
    bureau_url: str | None = None
    bureau_access_key: SecretStr | None = None
    bureau_timeout_seconds: Annotated[float, Field(gt=0)] = 10

    # Public demo (spec 007): one-click officers, notices, and a daily reset that DELETES data.
    public_demo: bool = False
    # Daily counters. Without Redis there is no visitor limit and no AI budget.
    redis_url: SecretStr | None = None
    redis_key_prefix: str = "loan-agent:"
    test_redis_url: str = "redis://127.0.0.1:6380/0"
    visitor_daily_limit: Annotated[int, Field(ge=0)] = 3
    ai_daily_token_budget: Annotated[int, Field(ge=0)] = 150_000
    ai_daily_usd_budget: Annotated[Decimal, Field(ge=0)] = Decimal("0.50")
    # Proxies in front of the app that add to X-Forwarded-For: 0 on a laptop, 1 on Cloud Run.
    trusted_proxies: Annotated[int, Field(ge=0)] = 0

    # Where the traces of agent runs go. Without an address nothing is sent.
    otel_exporter_otlp_endpoint: str | None = None

    @field_validator(
        "session_secret",
        "groq_api_key",
        "bureau_url",
        "bureau_access_key",
        "redis_url",
        "otel_exporter_otlp_endpoint",
        mode="before",
    )
    @classmethod
    def treat_an_empty_value_as_not_set(cls, value: object) -> object:
        return None if value == "" else value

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

    @model_validator(mode="after")
    def check_what_a_public_demo_needs(self) -> Self:
        if not self.public_demo:
            return self
        missing = []
        if self.redis_url is None:
            missing.append("REDIS_URL, or nothing limits the AI usage")
        if self.session_secret is None:
            missing.append("SESSION_SECRET, or a restart gives every visitor a new quota")
        if not DEMO_OFFICERS.keys() <= self.officer_keys.keys():
            missing.append("OFFICER_KEYS for officer-a and officer-b")
        if self.agent_max_runs != 1:
            missing.append("AGENT_MAX_RUNS=1, so that one run at most goes over the daily budget")
        if missing:
            raise ValueError(f"PUBLIC_DEMO needs {'; '.join(missing)}")
        return self


_OFFICER_ID = re.compile(r"[a-z0-9-]{1,50}")
_MIN_OFFICER_KEY_LENGTH = 16


@lru_cache
def get_settings() -> Settings:
    return Settings()


def session_secret() -> str:
    secret = get_settings().session_secret
    return secret.get_secret_value() if secret else _secret_of_this_process()


@lru_cache
def _secret_of_this_process() -> str:
    return secrets.token_urlsafe(32)
