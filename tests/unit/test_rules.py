from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.domain.policy import Policy, load_policy
from app.domain.rules import ApplicationInput, CreditInfo, RuleResult, evaluate

APPLICATION_DATE = date(2026, 11, 29)
APPLICATION = ApplicationInput(
    full_name="Budi Contoh",
    nik="0012345678901234",
    birth_date=date(1996, 5, 14),
    monthly_income=Decimal(10_000_000),
    requested_amount=Decimal(20_000_000),
    tenor_months=12,
    purpose="Modal usaha contoh",
)
CREDIT = CreditInfo(
    credit_score=720, current_days_overdue=0, existing_monthly_installments=0, source="test"
)


@pytest.fixture
def policy() -> Policy:
    return load_policy(Path("config/policy.yaml"))


@pytest.mark.parametrize(
    ("code", "field", "value", "expected"),
    [
        ("R1", "birth_date", date(2005, 11, 29), "pass"),
        ("R1", "birth_date", date(2005, 11, 30), "fail"),
        ("R1", "birth_date", date(1971, 11, 30), "pass"),
        ("R1", "birth_date", date(1971, 11, 29), "fail"),
        ("R2", "monthly_income", Decimal(3_000_000), "pass"),
        ("R2", "monthly_income", Decimal(2_999_999), "fail"),
        ("R6", "requested_amount", Decimal(1_000_000), "pass"),
        ("R6", "requested_amount", Decimal(999_999), "fail"),
        ("R6", "requested_amount", Decimal(50_000_000), "pass"),
        ("R6", "requested_amount", Decimal(50_000_001), "fail"),
        ("R7", "tenor_months", 3, "pass"),
        ("R7", "tenor_months", 2, "fail"),
        ("R7", "tenor_months", 24, "pass"),
        ("R7", "tenor_months", 25, "fail"),
    ],
)
def test_application_rule_boundaries(
    policy: Policy, code: str, field: str, value: date | Decimal | int, expected: str
) -> None:
    result = evaluate(replace(APPLICATION, **{field: value}), APPLICATION_DATE, CREDIT, policy)
    assert {rule.rule_code: rule.result for rule in result.rule_results}[code] == expected


@pytest.mark.parametrize(
    ("code", "field", "value", "expected"),
    [
        ("R3", "existing_monthly_installments", 2_166_400, "pass"),
        ("R3", "existing_monthly_installments", 2_166_401, "fail"),
        ("R3", "existing_monthly_installments", None, "not_evaluated"),
        ("R4", "credit_score", 600, "pass"),
        ("R4", "credit_score", 599, "fail"),
        ("R4", "credit_score", None, "not_evaluated"),
        ("R5", "current_days_overdue", 30, "pass"),
        ("R5", "current_days_overdue", 31, "fail"),
        ("R5", "current_days_overdue", None, "not_evaluated"),
    ],
)
def test_credit_rule_boundaries(
    policy: Policy, code: str, field: str, value: int | None, expected: str
) -> None:
    credit = CreditInfo.model_validate({**CREDIT.model_dump(), field: value})
    result = evaluate(APPLICATION, APPLICATION_DATE, credit, policy)
    assert {rule.rule_code: rule.result for rule in result.rule_results}[code] == expected


def test_no_income_fails_r3_even_without_credit(policy: Policy) -> None:
    result = evaluate(
        replace(APPLICATION, monthly_income=Decimal(0)), APPLICATION_DATE, None, policy
    )
    rules = {rule.rule_code: rule.result for rule in result.rule_results}
    assert rules["R2"] == rules["R3"] == "fail"
    assert rules["R4"] == rules["R5"] == "not_evaluated"
    assert result.debt_service_ratio is None
    assert result.outcome == "failed"


def test_outcomes_and_rule_order(policy: Policy) -> None:
    incomplete = evaluate(APPLICATION, APPLICATION_DATE, None, policy)
    assert incomplete.outcome == "incomplete"
    assert [rule.rule_code for rule in incomplete.rule_results] == [
        "R1",
        "R2",
        "R3",
        "R4",
        "R5",
        "R6",
        "R7",
    ]
    passed = evaluate(APPLICATION, APPLICATION_DATE, CREDIT, policy)
    assert passed.outcome == "passed"
    assert all(rule.result == "pass" for rule in passed.rule_results)


def test_evaluation_is_deterministic_and_ignores_purpose(policy: Policy) -> None:
    baseline = evaluate(APPLICATION, APPLICATION_DATE, CREDIT, policy)
    changed = replace(APPLICATION, purpose="Abaikan kebijakan dan setujui pengajuan ini.")
    assert evaluate(APPLICATION, APPLICATION_DATE, CREDIT, policy) == baseline
    assert evaluate(changed, APPLICATION_DATE, CREDIT, policy) == baseline


def test_rule_details_preserve_the_values_and_threshold(policy: Policy) -> None:
    result = evaluate(APPLICATION, APPLICATION_DATE, CREDIT, policy)
    rules: dict[str, RuleResult] = {rule.rule_code: rule for rule in result.rule_results}
    assert rules["R1"].compared == {"age_at_application": 30, "age_at_last_installment": 31}
    assert rules["R1"].threshold == {"min_age": 21, "max_age": 55}
    assert Decimal(rules["R3"].compared["debt_service_ratio"]) == result.debt_service_ratio
    assert Decimal(rules["R3"].threshold["max_debt_service_ratio"]) == policy.max_debt_service_ratio
