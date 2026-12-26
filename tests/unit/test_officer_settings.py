"""OFFICER_KEYS: demo officers and their own keys (specs/004, research.md decision 7)."""

import json

import pytest
from pydantic import ValidationError

from app.settings import Settings

KEY_A = "unit-test-key-for-a"
KEY_B = "unit-test-key-for-b"


def load(monkeypatch: pytest.MonkeyPatch, keys: dict[str, str]) -> Settings:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://unused")
    monkeypatch.setenv("OFFICER_KEYS", json.dumps(keys))
    return Settings(_env_file=None)


def test_officer_keys_are_read_from_json_and_hidden(monkeypatch: pytest.MonkeyPatch):
    settings = load(monkeypatch, {"officer-a": KEY_A, "officer-b": KEY_B})
    assert settings.officer_keys["officer-a"].get_secret_value() == KEY_A
    assert KEY_A not in repr(settings)


def test_there_are_no_officers_by_default(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://unused")
    monkeypatch.delenv("OFFICER_KEYS", raising=False)
    assert Settings(_env_file=None).officer_keys == {}


@pytest.mark.parametrize(
    ("keys", "problem"),
    [
        ({"officer-a": "short-key"}, "at least 16 characters"),
        ({"officer-a": KEY_A, "officer-b": KEY_A}, "different key"),
        ({"": KEY_A}, "officer identity"),
        ({"x" * 51: KEY_A}, "officer identity"),
        ({"Officer A": KEY_A}, "officer identity"),
    ],
)
def test_unsafe_officer_keys_are_refused_without_printing_them(
    monkeypatch: pytest.MonkeyPatch, keys: dict[str, str], problem: str
):
    with pytest.raises(ValidationError, match=problem) as refused:
        load(monkeypatch, keys)
    for key in keys.values():
        assert key not in str(refused.value)
