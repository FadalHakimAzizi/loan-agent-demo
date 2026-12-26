import pytest
from pydantic import ValidationError

from app.settings import Settings


def settings(**values: object) -> Settings:
    return Settings(_env_file=None, database_url="postgresql://unused", **values)


def test_the_initial_limits_are_those_of_the_specification(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENT_MAX_RUNS", raising=False)
    initial = settings()
    assert initial.agent_time_limit_seconds == 300
    assert initial.agent_step_limit == 15
    assert initial.agent_max_runs == 2
    assert initial.bureau_timeout_seconds == 10
    assert initial.llm_model == "openai/gpt-oss-120b"
    assert initial.injection_check_model == "openai/gpt-oss-20b"
    assert initial.injection_check_timeout_seconds == 10


def test_limits_change_through_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_STEP_LIMIT", "3")
    monkeypatch.setenv("AGENT_TIME_LIMIT_SECONDS", "1.5")
    changed = settings()
    assert changed.agent_step_limit == 3
    assert changed.agent_time_limit_seconds == 1.5


def test_empty_values_count_as_not_set() -> None:
    empty = settings(groq_api_key="", bureau_url="", bureau_access_key="")
    assert empty.groq_api_key is None
    assert empty.bureau_url is None
    assert empty.bureau_access_key is None


@pytest.mark.parametrize(
    "values",
    [
        {"agent_step_limit": 0},
        {"agent_time_limit_seconds": 0},
        {"agent_max_runs": -1},
        {"bureau_timeout_seconds": 0},
        {"llm_effort": "extreme"},
    ],
)
def test_unusable_values_are_refused(values: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        settings(**values)


def test_secrets_are_not_printed() -> None:
    printed = repr(settings(groq_api_key="not-a-real-key", bureau_access_key="also-not-real"))
    assert "not-a-real-key" not in printed
    assert "also-not-real" not in printed
