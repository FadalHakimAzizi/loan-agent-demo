"""Loading and validating the policy file (spec FR-012, FR-013; contracts/policy-file.md)."""

from decimal import Decimal, localcontext
from pathlib import Path

import pytest

from app.domain.policy import PolicyError, load_policy, policy_version

INITIAL_POLICY = Path("config/policy.yaml")

VALID_LINES = {
    "min_age": "21",
    "max_age_at_last_installment": "55",
    "min_monthly_income": "3000000",
    "max_debt_service_ratio": '"0.40"',
    "min_credit_score": "600",
    "max_current_days_overdue": "30",
    "min_amount": "1000000",
    "max_amount": "50000000",
    "min_tenor_months": "3",
    "max_tenor_months": "24",
    "monthly_interest_rate": '"0.015"',
}


def write_policy(tmp_path: Path, overrides: dict[str, str | None], extra: str = "") -> Path:
    """Write a policy file from VALID_LINES; a value of None removes the field."""
    lines = {**VALID_LINES, **overrides}
    body = "\n".join(f"{key}: {value}" for key, value in lines.items() if value is not None)
    path = tmp_path / "policy.yaml"
    path.write_text(body + "\n" + extra, encoding="utf-8")
    return path


def test_initial_policy_file_loads_with_exact_decimals():
    policy = load_policy(INITIAL_POLICY)
    assert policy.min_age == 21
    assert policy.max_age_at_last_installment == 55
    assert policy.max_debt_service_ratio == Decimal("0.40")
    assert policy.monthly_interest_rate == Decimal("0.015")
    assert policy.min_amount == Decimal("1000000")


def test_missing_file_is_refused(tmp_path):
    with pytest.raises(PolicyError, match="not found"):
        load_policy(tmp_path / "missing.yaml")


def test_invalid_yaml_is_refused(tmp_path):
    path = tmp_path / "policy.yaml"
    path.write_text("min_age: [21\n", encoding="utf-8")
    with pytest.raises(PolicyError, match="YAML"):
        load_policy(path)


def test_a_file_that_is_not_a_mapping_is_refused(tmp_path):
    path = tmp_path / "policy.yaml"
    path.write_text("- just\n- a list\n", encoding="utf-8")
    with pytest.raises(PolicyError, match="mapping"):
        load_policy(path)


def test_missing_field_is_refused(tmp_path):
    path = write_policy(tmp_path, {"min_credit_score": None})
    with pytest.raises(PolicyError, match="min_credit_score"):
        load_policy(path)


def test_unknown_field_is_refused(tmp_path):
    path = write_policy(tmp_path, {}, extra="max_loans: 3\n")
    with pytest.raises(PolicyError, match="max_loans"):
        load_policy(path)


def test_wrong_type_is_refused(tmp_path):
    path = write_policy(tmp_path, {"min_age": '"twenty-one"'})
    with pytest.raises(PolicyError, match="min_age"):
        load_policy(path)


def test_decimal_written_as_float_is_refused(tmp_path):
    path = write_policy(tmp_path, {"max_debt_service_ratio": "0.40"})
    with pytest.raises(PolicyError, match="max_debt_service_ratio"):
        load_policy(path)


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"min_age": "60"}, "min_age"),
        ({"min_amount": "60000000"}, "min_amount"),
        ({"min_tenor_months": "36"}, "min_tenor_months"),
    ],
)
def test_minimum_above_maximum_is_refused(tmp_path, overrides, field):
    path = write_policy(tmp_path, overrides)
    with pytest.raises(PolicyError, match=field):
        load_policy(path)


@pytest.mark.parametrize(
    "field",
    [
        "min_age",
        "min_monthly_income",
        "max_current_days_overdue",
        "min_amount",
        "min_tenor_months",
    ],
)
def test_negative_values_are_refused(tmp_path, field):
    path = write_policy(tmp_path, {field: "-1"})
    with pytest.raises(PolicyError, match=field):
        load_policy(path)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("max_debt_service_ratio", '"1.5"'),
        ("max_debt_service_ratio", '"-0.1"'),
        ("monthly_interest_rate", '"1.2"'),
        ("monthly_interest_rate", '"-0.01"'),
    ],
)
def test_ratio_and_rate_outside_zero_to_one_are_refused(tmp_path, field, value):
    path = write_policy(tmp_path, {field: value})
    with pytest.raises(PolicyError, match=field):
        load_policy(path)


def test_zero_interest_rate_is_allowed(tmp_path):
    path = write_policy(tmp_path, {"monthly_interest_rate": '"0"'})
    assert load_policy(path).monthly_interest_rate == Decimal("0")


@pytest.mark.parametrize("value", ["299", "851"])
def test_credit_score_outside_scale_is_refused(tmp_path, value):
    path = write_policy(tmp_path, {"min_credit_score": value})
    with pytest.raises(PolicyError, match="min_credit_score"):
        load_policy(path)


def test_version_has_the_documented_format():
    version = policy_version(load_policy(INITIAL_POLICY))
    assert version.startswith("sha256:")
    assert len(version) == len("sha256:") + 12


def test_version_ignores_comments_and_name(tmp_path):
    first = load_policy(write_policy(tmp_path, {}, extra='name: "first"\n'))
    second = load_policy(write_policy(tmp_path, {}, extra='# a comment\nname: "second"\n'))
    assert policy_version(first) == policy_version(second)


def test_version_changes_when_a_value_changes(tmp_path):
    before = load_policy(write_policy(tmp_path, {}))
    after = load_policy(write_policy(tmp_path, {"max_debt_service_ratio": '"0.35"'}))
    assert policy_version(before) != policy_version(after)


def test_version_is_the_same_for_equal_values_written_differently(tmp_path):
    plain = load_policy(write_policy(tmp_path, {"max_debt_service_ratio": '"0.4"'}))
    padded = load_policy(write_policy(tmp_path, {"max_debt_service_ratio": '"0.40"'}))
    assert policy_version(plain) == policy_version(padded)


def test_version_uses_all_decimal_digits_independently_of_the_decimal_context(tmp_path: Path):
    first = load_policy(
        write_policy(tmp_path, {"max_debt_service_ratio": '"0.412345678901234567890123456781"'})
    )
    second = load_policy(
        write_policy(tmp_path, {"max_debt_service_ratio": '"0.412345678901234567890123456782"'})
    )
    version = policy_version(first)
    assert version != policy_version(second)

    with localcontext(prec=6):
        assert policy_version(first) == version
