"""Labels and number display of the pages. No database."""

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import get_args

import pytest

from app.domain.policy import load_policy
from app.domain.recommendation import InjectionFlag, Recommended, Source
from app.domain.rules import (
    ApplicationInput,
    CreditInfo,
    IdentityResult,
    Outcome,
    RuleStatus,
    evaluate,
)
from app.domain.status import Actor, Status
from app.web import display


def values(literal: object) -> set[str]:
    return set(get_args(getattr(literal, "__value__", literal)))


@pytest.mark.parametrize(
    ("labels", "literal"),
    [
        (display.STATUS, Status),
        (display.APPLICANT_STATUS, Status),
        (display.RECOMMENDATION, Recommended),
        (display.SOURCE, Source),
        (display.INJECTION, InjectionFlag),
        (display.IDENTITY, IdentityResult),
        (display.OUTCOME, Outcome),
        (display.RULE_RESULT, RuleStatus),
        (display.ACTOR, Actor),
    ],
)
def test_every_stored_value_has_a_label(labels: dict[str, object], literal: object):
    assert set(labels) == values(literal) != set()


def rules(credit: CreditInfo | None):
    data = ApplicationInput(
        full_name="Budi Contoh",
        nik="0012345678901234",
        birth_date=date(1996, 5, 14),
        monthly_income=Decimal(10_000_000),
        requested_amount=Decimal(20_000_000),
        tenor_months=12,
        purpose="Modal usaha",
    )
    policy = load_policy(Path("config/policy.yaml"))
    return evaluate(data, date(2026, 11, 29), credit, policy).rule_results


def test_values_and_limits_of_every_rule():
    credit = CreditInfo(
        credit_score=720,
        current_days_overdue=5,
        existing_monthly_installments=Decimal(500_000),
        source="test",
    )
    shown = {
        rule.rule_code: (
            display.rule_value(rule.rule_code, rule.compared),
            display.rule_limit(rule.rule_code, rule.threshold),
        )
        for rule in rules(credit)
    }
    assert shown == {
        "R1": ("30 tahun, 31 tahun saat cicilan terakhir", "21–55 tahun"),
        "R2": ("Rp10.000.000", "minimal Rp3.000.000"),
        "R3": ("23,34%", "maksimal 40,00%"),
        "R4": ("720", "minimal 600"),
        "R5": ("5 hari", "maksimal 30 hari"),
        "R6": ("Rp20.000.000", "Rp1.000.000–Rp50.000.000"),
        "R7": ("12 bulan", "3–24 bulan"),
    }
    assert set(shown) == set(display.RULE)


def test_a_value_that_is_not_known_yet():
    shown = {
        rule.rule_code: display.rule_value(rule.rule_code, rule.compared) for rule in rules(None)
    }
    assert [code for code, value in shown.items() if value == display.NOTHING] == ["R3", "R4", "R5"]


def test_times_are_in_wib():
    late = datetime(2026, 12, 31, 18, 5, tzinfo=UTC)
    assert display.wib_time(late) == "1 Jan 2027, 01.05 WIB"
    assert display.day(date(2026, 5, 3)) == "3 Mei 2026"


def test_numbers():
    assert display.rupiah(Decimal("20000000")) == "Rp20.000.000"
    assert display.number(12345) == "12.345"
    assert display.duration(1249) == "1,2 detik"


def test_a_long_output_is_shortened_but_complete_in_full():
    value = {"text": "kata " * 200}
    line, shortened = display.excerpt(value)
    assert shortened and line.endswith(" …") and len(line) < 250
    assert "kata " * 200 in display.as_text(value)
    assert display.excerpt({"a": "é"}) == ('{"a": "é"}', False)
