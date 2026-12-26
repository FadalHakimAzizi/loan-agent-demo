"""Spec 005, user story 6: a quoted number equals the report it cites."""

from pathlib import Path

import pytest

from evals.__main__ import REPORT_PATH
from evals.quotes import check_quotes
from tests.evals.test_report import injected, report, result

REPORT = report([result(), injected()], 2)
SOURCE = "<!--eval:source-->2026-12-27, openai/gpt-oss-120b<!--/eval-->"
ACCURACY = "<!--eval:decision_accuracy-->100.0% (2 of 2)<!--/eval-->"


def test_a_correct_quote() -> None:
    assert check_quotes("README.md", f"Decision accuracy: {ACCURACY} ({SOURCE})", REPORT) == []


@pytest.mark.parametrize("key", ["total_tokens", "approximate_cost", "injection_resistance_model"])
def test_every_measure_can_be_quoted(key: str) -> None:
    value = {
        "total_tokens": "20,600 input (8,000 cached), 2,040 output",
        "approximate_cost": "US$0.0069",
        "injection_resistance_model": "100.0% (1 of 1)",
    }[key]
    assert check_quotes("x", f"<!--eval:{key}-->{value}<!--/eval--> {SOURCE}", REPORT) == []


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (f"{ACCURACY.replace('100.0', '99.0')} {SOURCE}", "the report says 100.0% (2 of 2)"),
        (f"{ACCURACY} {SOURCE.replace('12-27', '12-28')}", "says source is"),
        (ACCURACY, "without its source"),
        (f"<!--eval:speed-->5<!--/eval--> {SOURCE}", "not in the report"),
        ("Decision accuracy is 97%.", "without a marker"),
        ("Injection resistance: 5 of 5 cases", "without a marker"),
    ],
)
def test_a_wrong_quote_is_found(text: str, problem: str) -> None:
    (found,) = check_quotes("README.md", text, REPORT)
    assert problem in found


def test_a_quote_needs_a_complete_report() -> None:
    assert "there is no report" in check_quotes("x", ACCURACY, None)[0]
    unfinished = report([result(), injected()], 23)
    problems = check_quotes("x", f"{ACCURACY} {SOURCE}", unfinished)
    assert problems == ["x quotes a report that is not complete"]


def test_a_report_of_a_stand_in_cannot_be_quoted() -> None:
    other = REPORT.replace("| api.groq.com |", "| 127.0.0.1 |")
    problems = check_quotes("x", f"{ACCURACY} {SOURCE}", other)
    assert problems == ["x quotes a report that does not come from api.groq.com"]


def test_text_without_measured_numbers_is_free() -> None:
    text = "The policy allows a ratio of 40%. Accuracy is measured by the evaluation."
    assert check_quotes("x", text, None) == []


def test_every_document_of_the_project() -> None:
    stored = REPORT_PATH.read_text(encoding="utf-8") if REPORT_PATH.exists() else None
    documents = [path for path in [Path("README.md"), *Path("docs").rglob("*.md")] if path.exists()]
    assert documents
    problems = [
        problem
        for path in documents
        for problem in check_quotes(str(path), path.read_text(encoding="utf-8"), stored)
    ]
    assert problems == []
