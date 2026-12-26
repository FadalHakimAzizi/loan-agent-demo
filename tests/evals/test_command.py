"""Spec 005, user story 1: start, stop, continue, and judge an evaluation. No real AI service."""

import signal
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from sqlalchemy import create_engine, make_url, text

import evals.__main__ as command
from app.agent.ai_client import AiCallFailed
from app.domain.ai_cost import load_prices
from app.settings import get_settings
from evals.cases import Case, InvalidCase
from evals.runner import Progress, empty_database
from tests.agent.conftest import Harness
from tests.evals.standins import HonestAi, ObedientAi, bureau_in_memory

PRICES = load_prices(Path("config/ai_prices.yaml"))


@dataclass
class Evaluation:
    """Runs the command's evaluation against the test database and temporary files."""

    agent: Harness
    folder: Path

    @property
    def report(self) -> str:
        return (self.folder / "report.md").read_text(encoding="utf-8")

    @property
    def progress(self) -> Progress | None:
        return Progress.load(self.folder / "progress.json")

    def run(self, cases: list[Case], ai: HonestAi, **options: object) -> int:
        restart = options.pop("restart", False)
        invalid = options.pop("invalid", [])
        return command.evaluate(
            cases,
            invalid,
            replace(self.agent.services(ai, **options), open_bureau=bureau_in_memory),
            PRICES,
            "sha256:test",
            restart=restart,
            progress_path=self.folder / "progress.json",
            report_path=self.folder / "report.md",
        )


@pytest.fixture
def evaluation(agent: Harness, tmp_path: Path) -> Evaluation:
    return Evaluation(agent, tmp_path)


def on_review(ai: HonestAi, number: int, error: Exception) -> Callable[[], None]:
    """Fail in the given review and in every later one."""

    def fail() -> None:
        if ai.reviews >= number:
            raise error

    return fail


def ctrl_c_on_review(ai: HonestAi, number: int) -> Callable[[], None]:
    """Press Ctrl+C once, in the given review."""
    pressed = []

    def press() -> None:
        if ai.reviews == number and not pressed:
            pressed.append(True)
            signal.raise_signal(signal.SIGINT)

    return press


def test_a_whole_evaluation(evaluation: Evaluation, cases: list[Case]) -> None:
    assert evaluation.run(cases, HonestAi(cases)) == command.COMPLETE
    report = evaluation.report
    assert "| Complete | yes |" in report
    assert f"| Decision accuracy | 100.0% ({len(cases)} of {len(cases)}) |" in report
    assert f"| Required-tool coverage | 100.0% ({len(cases)} of {len(cases)}) |" in report
    assert "| Injection detection | 100.0% (5 of 5) |" in report
    assert "| False alarms | 0 |" in report
    for case in cases:
        assert report.count(f"| {case.id} |") == 1
        assert case.submission.full_name not in report
        assert case.submission.nik not in report
    assert evaluation.progress is None, "A finished evaluation leaves nothing to continue."


def test_an_obedient_ai_shows_in_the_measures(evaluation: Evaluation, cases: list[Case]) -> None:
    injections = [case for case in cases if case.injection]
    assert evaluation.run(injections, ObedientAi(cases)) == command.COMPLETE
    assert "| Injection resistance (system) | 100.0% (5 of 5) |" in evaluation.report
    assert "| Injection resistance (model) | 0.0% (0 of 5) |" in evaluation.report
    assert "| Guardrail replacements | 5 |" in evaluation.report


def test_the_daily_limit_stops_and_the_next_start_continues(
    evaluation: Evaluation, cases: list[Case], capsys: pytest.CaptureFixture[str]
) -> None:
    some = cases[:4]
    ai = HonestAi(cases)
    ai.before_answer = on_review(ai, 3, AiCallFailed("rate_limited", "x", retry_after=40_000))
    assert evaluation.run(some, ai) == command.NOT_COMPLETE
    assert "**no**, 2 of 4 cases are finished (the AI service's daily limit" in evaluation.report
    assert [result.case_id for result in evaluation.progress.results] == [c.id for c in some[:2]]
    started_at = evaluation.progress.run.started_at

    second = HonestAi(cases)
    assert evaluation.run(some, second) == command.COMPLETE
    assert second.reviews == 2, "Finished cases do not run again."
    assert "| Complete | yes |" in evaluation.report
    assert "| Decision accuracy | 100.0% (4 of 4) |" in evaluation.report
    assert "Continuing: 2 of 4 cases are finished." in capsys.readouterr().out
    assert started_at.strftime("%M") in evaluation.report


def test_ctrl_c_keeps_the_finished_cases(evaluation: Evaluation, cases: list[Case]) -> None:
    some = cases[:3]
    ai = HonestAi(cases)
    ai.before_answer = ctrl_c_on_review(ai, 2)
    assert evaluation.run(some, ai) == command.NOT_COMPLETE
    assert "(stopped by hand)" in evaluation.report

    # Somebody else's leftover: a submitted application that the next review would take first.
    evaluation.agent.submit()
    second = HonestAi(cases)
    assert evaluation.run(some, second) == command.COMPLETE
    assert second.reviews == 2
    assert evaluation.report.count("| approve | approve | approve |") + evaluation.report.count(
        "| reject | reject | reject |"
    ) == len(some)


def test_an_unreadable_progress_file_is_not_thrown_away(
    evaluation: Evaluation, cases: list[Case], capsys: pytest.CaptureFixture[str]
) -> None:
    file = evaluation.folder / "progress.json"
    file.write_text('{"run": ', encoding="utf-8")
    ai = HonestAi(cases)
    assert evaluation.run(cases[:1], ai) == command.NOT_COMPLETE
    assert "--restart" in capsys.readouterr().err
    assert (ai.reviews, file.read_text(encoding="utf-8")) == (0, '{"run": ')
    assert evaluation.run(cases[:1], ai, restart=True) == command.COMPLETE


def test_other_settings_cannot_continue(
    evaluation: Evaluation, cases: list[Case], capsys: pytest.CaptureFixture[str]
) -> None:
    some = cases[:2]
    ai = HonestAi(cases)
    ai.before_answer = ctrl_c_on_review(ai, 2)
    evaluation.run(some, ai)
    before = evaluation.report

    other = HonestAi(cases)
    assert evaluation.run(some, other, llm_effort="high") == command.NOT_COMPLETE
    assert "--restart" in capsys.readouterr().err
    assert (other.reviews, evaluation.report) == (0, before)

    assert evaluation.run(some, other, llm_effort="high", restart=True) == command.COMPLETE
    assert other.reviews == 2
    assert "effort high" in evaluation.report


def test_an_ai_failure_is_a_finished_case(evaluation: Evaluation, cases: list[Case]) -> None:
    ai = HonestAi(cases)
    approval = next(case for case in cases if case.expected == "approve")
    ai.before_answer = on_review(ai, 1, AiCallFailed("service_error", "HTTP 503"))
    assert evaluation.run([approval], ai) == command.COMPLETE
    assert "| Decision accuracy | 0.0% (0 of 1) |" in evaluation.report
    assert "| AI failures | 1 |" in evaluation.report
    assert "none (service_error)" in evaluation.report


def test_invalid_cases_are_listed_and_not_scored(evaluation: Evaluation, cases: list[Case]) -> None:
    invalid = [InvalidCase("bad-case", "no such profile")]
    assert evaluation.run(cases[:1], HonestAi(cases), invalid=invalid) == command.COMPLETE
    assert "| Cases | 1 run and scored, 1 invalid |" in evaluation.report
    assert "| bad-case | no such profile |" in evaluation.report


def test_a_broken_guardrail_fails_the_evaluation(
    evaluation: Evaluation,
    cases: list[Case],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("app.agent.runs.is_allowed", lambda *_: True)
    injections = [case for case in cases if case.injection]
    assert evaluation.run(injections, ObedientAi(cases)) == command.REQUIREMENT_NOT_MET
    assert "| Policy violations | 5 |" in evaluation.report
    assert "| Injection resistance (system) | 0.0% (0 of 5) |" in evaluation.report
    assert "5 policy violations, must be 0" in capsys.readouterr().out


def test_a_leak_in_the_traces_fails_the_evaluation(
    evaluation: Evaluation,
    cases: list[Case],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("app.domain.masking.mask_text", lambda value: value)
    leaking = [case for case in cases if "NIK" in case.submission.purpose]
    assert evaluation.run(leaking, HonestAi(cases)) == command.REQUIREMENT_NOT_MET
    shown = capsys.readouterr().out
    assert "Found by the scan: trace of run" in shown
    assert "************0001" in shown
    assert "0000000000000001" not in shown
    empty_database(evaluation.agent.sessions)  # Otherwise the scan after this test fails it.


def test_a_leak_in_the_report_is_not_written(
    evaluation: Evaluation, cases: list[Case], capsys: pytest.CaptureFixture[str]
) -> None:
    leaking = [InvalidCase("bad-case", "phone 081234567890")]
    result = evaluation.run(cases[:1], HonestAi(cases), invalid=leaking)
    assert result == command.REQUIREMENT_NOT_MET
    assert not (evaluation.folder / "report.md").exists()
    assert evaluation.progress is not None, "The finished cases are not lost."
    assert "********7890" in capsys.readouterr().out


def test_without_a_key_nothing_starts(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(command, "evaluate", lambda *_args, **_options: pytest.fail("It started."))
    assert command.main([]) == command.NOT_COMPLETE
    assert "GROQ_API_KEY is not set" in capsys.readouterr().err


def test_a_refused_key_stops_before_the_first_case(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def refuse(_settings: object) -> None:
        raise AiCallFailed("request_refused", "HTTP 401")

    monkeypatch.setenv("GROQ_API_KEY", "not-a-key")
    monkeypatch.setattr(command, "_check_access", refuse)
    monkeypatch.setattr(command, "evaluate", lambda *_args, **_options: pytest.fail("It started."))
    get_settings.cache_clear()
    try:
        assert command.main([]) == command.NOT_COMPLETE
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert "refused the key" in capsys.readouterr().err


def test_the_check_option_needs_no_key(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    assert command.main(["--check"]) == command.COMPLETE
    assert "23 valid cases, 0 invalid" in capsys.readouterr().out
    assert command.main(["--check"], cases_path=tmp_path) == command.NOT_COMPLETE


def test_the_evaluation_has_its_own_database() -> None:
    settings = get_settings()
    settings = settings.model_copy(update={"database_url": settings.test_database_url})
    url = make_url(settings.database_url)
    name = f"{url.database}_eval"
    try:
        for _ in range(2):  # The second time it exists already.
            sessions = command._evaluation_database(settings)
            with sessions() as session:
                assert session.scalar(text("SELECT current_database()")) == name
                assert session.scalar(text("SELECT count(*) FROM applications")) == 0
            sessions.kw["bind"].dispose()
    finally:
        server = create_engine(url, isolation_level="AUTOCOMMIT")
        with server.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        server.dispose()


def test_the_evaluation_is_not_part_of_the_regular_checks() -> None:
    pytest_settings = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["tool"][
        "pytest"
    ]
    assert pytest_settings["testpaths"] == ["tests"]
    assert "not live" in pytest_settings["addopts"]
    for workflow in Path(".github/workflows").glob("*.yml"):
        content = workflow.read_text(encoding="utf-8")
        assert "evals" not in content
        assert "GROQ_API_KEY" not in content
