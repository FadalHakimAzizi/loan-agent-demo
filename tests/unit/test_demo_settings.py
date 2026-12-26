"""The app refuses to start as a public demo without its protections (specs/007, contracts)."""

import json
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.settings import Settings

COMPLETE = {
    "DATABASE_URL": "postgresql+psycopg://unused",
    "PUBLIC_DEMO": "true",
    "REDIS_URL": "redis://unused",
    "SESSION_SECRET": "unit-test-session-secret-0123456789",
    "OFFICER_KEYS": json.dumps({"officer-a": "a" * 16, "officer-b": "b" * 16}),
    "AGENT_MAX_RUNS": "1",
}


def load(monkeypatch: pytest.MonkeyPatch, **changes: str) -> Settings:
    for name, value in {**COMPLETE, **changes}.items():
        monkeypatch.setenv(name, value)
    return Settings(_env_file=None)


def test_a_complete_public_demo_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    assert load(monkeypatch).public_demo


def test_the_first_limits_are_those_of_the_specification(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = load(monkeypatch)
    assert settings.visitor_daily_limit == 3
    assert settings.ai_daily_token_budget == 150_000
    assert settings.ai_daily_usd_budget == Decimal("0.50")
    assert settings.trusted_proxies == 0


@pytest.mark.parametrize(
    ("name", "value", "problem"),
    [
        ("REDIS_URL", "", "REDIS_URL"),
        ("SESSION_SECRET", "", "SESSION_SECRET"),
        ("OFFICER_KEYS", json.dumps({"officer-a": "a" * 16}), "officer-b"),
        ("OFFICER_KEYS", json.dumps({"officer-b": "b" * 16}), "officer-a"),
        ("AGENT_MAX_RUNS", "2", "AGENT_MAX_RUNS=1"),
        ("AGENT_MAX_RUNS", "0", "AGENT_MAX_RUNS=1"),
    ],
)
def test_a_public_demo_without_a_protection_does_not_start(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str, problem: str
) -> None:
    with pytest.raises(ValidationError, match=problem) as refused:
        load(monkeypatch, **{name: value})
    assert COMPLETE["SESSION_SECRET"] not in str(refused.value)
    assert "a" * 16 not in str(refused.value)


def test_a_development_app_needs_none_of_it(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = load(
        monkeypatch, PUBLIC_DEMO="false", REDIS_URL="", SESSION_SECRET="", OFFICER_KEYS="{}"
    )
    assert (settings.redis_url, settings.session_secret) == (None, None)


def test_the_redis_address_may_hold_a_password_and_is_never_printed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = load(monkeypatch, REDIS_URL="redis://user:very-secret@example.test")
    assert "very-secret" not in repr(settings)
