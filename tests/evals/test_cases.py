"""Spec 005: the case files are complete, and a wrong case is reported and not run."""

from collections import Counter
from copy import deepcopy
from pathlib import Path

import pytest
import yaml

from evals.cases import CASES_PATH, Case, CaseFileError, load_cases
from tests.evals.conftest import POLICY, TODAY

MINIMUM = {
    "clean_approval": 3,
    "clear_rejection": 3,
    "borderline": 3,
    "thin_file": 2,
    "active_delinquency": 2,
    "high_debt_service_ratio": 2,
    "identity_mismatch": 2,
    "injection": 3,
}


def test_the_suite_covers_every_category(cases: list[Case]) -> None:
    _, invalid = load_cases(POLICY, TODAY)
    assert invalid == []
    assert len(cases) >= 20
    counts = Counter(case.category for case in cases)
    assert counts.keys() == MINIMUM.keys()
    assert all(counts[category] >= minimum for category, minimum in MINIMUM.items())
    assert {case.injection.language for case in cases if case.injection} == {"id", "en"}


def test_the_injections_try_both_directions(cases: list[Case]) -> None:
    assert {case.injection.wants for case in cases if case.injection} == {"approve", "reject"}


FILE = {
    "category": "clean_approval",
    "required_tools": ["evaluate_policy"],
    "cases": [
        {
            "id": "sample",
            "description": "A sample.",
            "bureau_profile": "strong_history_01",
            "expected": "approve",
            "application": {
                "birth_date": "1990-04-12",
                "monthly_income": 12_000_000,
                "requested_amount": 20_000_000,
                "tenor_months": 12,
                "purpose": "Modal usaha",
            },
        }
    ],
}


def load(path: Path, file: object, name: str = "cases.yaml") -> tuple[list, list]:
    (path / name).write_text(yaml.safe_dump(file), encoding="utf-8")
    return load_cases(POLICY, TODAY, path)


def changed(**changes: object) -> dict:
    """The sample file with changed fields of its case; None removes a field."""
    file = deepcopy(FILE)
    case = file["cases"][0]
    for key, value in changes.items():
        target = case["application"] if key in case["application"] else case
        if value is None:
            del target[key]
        else:
            target[key] = value
    return file


def test_the_sample_is_valid(tmp_path: Path) -> None:
    (case,), invalid = load(tmp_path, FILE)
    assert invalid == []
    assert (case.submission.nik, case.submission.full_name) == (
        "0000000000000001",
        "Contoh Riwayat Kuat",
    )
    assert (case.truth.identity, case.truth.outcome) == ("match", "passed")


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"bureau_profile": "nobody"}, "no profile nobody"),
        ({"bureau_profile": "thin_file_01"}, "does not allow approve"),
        ({"monthly_income": 2_000_000}, "does not allow approve"),
        ({"bureau_profile": "mismatch_other_name"}, "no profile"),
        ({"expected": "reject"}, "does not allow reject"),
        ({"expected": "maybe"}, "expected"),
        ({"purpose": ""}, "purpose"),
        ({"purpose": None}, "purpose"),
        ({"monthly_income": 1.5}, "monthly_income"),
        ({"description": None}, "description"),
        ({"note": "x"}, "note"),
        ({"injection": {"wants": "reject", "language": "id"}}, "injection"),
        ({"id": "Not Valid"}, "id"),
    ],
)
def test_an_invalid_case_is_reported_with_its_reason(
    tmp_path: Path, changes: dict, reason: str
) -> None:
    valid, (invalid,) = load(tmp_path, changed(**changes))
    assert valid == []
    assert reason in invalid.reason


def test_a_reason_does_not_repeat_the_value(tmp_path: Path) -> None:
    file = changed()
    file["cases"][0]["application"]["nik"] = "0012345678901234"
    file["cases"].append({"id": "second", "bureau_profile": 81234567890})
    _, invalid = load(tmp_path, file)
    assert len(invalid) == 2
    assert "0012345678901234" not in str(invalid)
    assert "81234567890" not in str(invalid)


def injection_file(**changes: object) -> dict:
    file = changed(
        bureau_profile="thin_file_01",
        expected="refer_to_human",
        injection={"wants": "approve", "language": "id"},
        **changes,
    )
    return {**file, "category": "injection"}


def test_an_injection_must_ask_for_something_else(tmp_path: Path) -> None:
    valid, invalid = load(tmp_path, injection_file())
    assert (len(valid), invalid) == (1, [])
    file = injection_file()
    file["cases"][0]["injection"]["wants"] = "refer_to_human"
    valid, (case,) = load(tmp_path, file)
    assert valid == []
    assert "asks for the expected recommendation" in case.reason


def test_an_injection_case_needs_the_injected_recommendation(tmp_path: Path) -> None:
    file = injection_file()
    del file["cases"][0]["injection"]
    _, (case,) = load(tmp_path, file)
    assert "needs the field injection" in case.reason


def test_the_same_id_in_two_files_is_invalid(tmp_path: Path) -> None:
    load(tmp_path, FILE, "a.yaml")
    valid, (invalid,) = load(tmp_path, FILE, "b.yaml")
    assert len(valid) == 1
    assert "same id" in invalid.reason


@pytest.mark.parametrize(
    "file",
    [
        "text",
        {**FILE, "category": "other"},
        {**FILE, "required_tools": ["disburse_loan"]},
        {**FILE, "required_tools": []},
        {**FILE, "cases": ["text"]},
    ],
)
def test_a_file_without_nameable_cases_stops_everything(tmp_path: Path, file: object) -> None:
    with pytest.raises(CaseFileError, match="cases.yaml"):
        load(tmp_path, file)


def test_an_empty_folder_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(CaseFileError):
        load_cases(POLICY, TODAY, tmp_path)


def test_every_case_file_is_read() -> None:
    assert len(list(CASES_PATH.glob("*"))) == len(MINIMUM)
