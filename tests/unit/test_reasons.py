from decimal import Decimal

import pytest

from app.domain.reasons import explain_rule, format_percent, format_rupiah


def test_number_formats() -> None:
    assert format_rupiah(Decimal("3000000")) == "Rp3.000.000"
    assert format_percent(Decimal("46.2")) == "46,20%"
    assert format_percent(Decimal("46.205")) == "46,21%"


@pytest.mark.parametrize(
    ("code", "result", "compared", "threshold", "expected"),
    [
        (
            "R1",
            "pass",
            {"age_at_application": 30, "age_at_last_installment": 31},
            {"min_age": 21, "max_age": 55},
            "31 tahun",
        ),
        (
            "R1",
            "fail",
            {"age_at_application": 20, "age_at_last_installment": 21},
            {"min_age": 21, "max_age": 55},
            "di luar batas",
        ),
        (
            "R2",
            "pass",
            {"monthly_income": "3500000"},
            {"min_monthly_income": "3000000"},
            "Rp3.500.000",
        ),
        (
            "R2",
            "fail",
            {"monthly_income": "2000000"},
            {"min_monthly_income": "3000000"},
            "di bawah",
        ),
        (
            "R3",
            "pass",
            {"debt_service_ratio": "0.38"},
            {"max_debt_service_ratio": "0.40"},
            "38,00%",
        ),
        (
            "R3",
            "fail",
            {"debt_service_ratio": "0.462"},
            {"max_debt_service_ratio": "0.40"},
            "melebihi",
        ),
        (
            "R3",
            "fail",
            {"debt_service_ratio": None},
            {"max_debt_service_ratio": "0.40"},
            "penghasilan Rp0",
        ),
        (
            "R3",
            "not_evaluated",
            {"debt_service_ratio": None},
            {"max_debt_service_ratio": "0.40"},
            "total cicilan berjalan",
        ),
        ("R4", "pass", {"credit_score": 600}, {"min_credit_score": 600}, "600"),
        ("R4", "fail", {"credit_score": 599}, {"min_credit_score": 600}, "di bawah"),
        ("R4", "not_evaluated", {"credit_score": None}, {"min_credit_score": 600}, "skor kredit"),
        ("R5", "pass", {"current_days_overdue": 30}, {"max_current_days_overdue": 30}, "30 hari"),
        ("R5", "fail", {"current_days_overdue": 31}, {"max_current_days_overdue": 30}, "melebihi"),
        (
            "R5",
            "not_evaluated",
            {"current_days_overdue": None},
            {"max_current_days_overdue": 30},
            "hari tunggakan",
        ),
        (
            "R6",
            "pass",
            {"requested_amount": "1000000"},
            {"min_amount": "1000000", "max_amount": "50000000"},
            "Rp1.000.000",
        ),
        (
            "R6",
            "fail",
            {"requested_amount": "50000001"},
            {"min_amount": "1000000", "max_amount": "50000000"},
            "di luar batas",
        ),
        (
            "R7",
            "pass",
            {"tenor_months": 3},
            {"min_tenor_months": 3, "max_tenor_months": 24},
            "3 bulan",
        ),
        (
            "R7",
            "fail",
            {"tenor_months": 25},
            {"min_tenor_months": 3, "max_tenor_months": 24},
            "di luar batas",
        ),
    ],
)
def test_reason_for_each_rule_and_result(
    code: str,
    result: str,
    compared: dict[str, int | str | None],
    threshold: dict[str, int | str],
    expected: str,
) -> None:
    assert expected in explain_rule(code, result, compared, threshold)
