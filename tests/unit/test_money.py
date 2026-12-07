from decimal import Decimal

import pytest

from app.domain.money import annuity_installment, debt_service_ratio, ratio_within_limit


@pytest.mark.parametrize(
    ("principal", "rate", "months", "expected"),
    [
        (20_000_000, "0.015", 12, 1_833_600),
        (1_000_000, "0.015", 3, 343_383),
        (1_000_000, "0.015", 24, 49_925),
        (50_000_000, "0.015", 3, 17_169_149),
        (50_000_000, "0.015", 24, 2_496_206),
        (10_000_000, "0.015", 6, 1_755_253),
        (3_000_000, "0.015", 9, 358_830),
        (7_500_000, "0.015", 18, 478_544),
        (1_000_001, "0.015", 7, 151_557),
        (123_456, "0.10", 6, 28_347),
        (9_999_999, "0.01", 12, 888_488),
        (4_321_000, "0.05", 24, 313_147),
        (1_000_000, "0", 3, 333_334),
        (1_000_001, "0", 3, 333_334),
        (1_000_002, "0", 3, 333_334),
        (1_000_000, "0.015", 1, 1_015_000),
        (999_999_999_999_999, "0.015", 1, 1_014_999_999_999_999),
        (1, "1", 1, 2),
        (1, "0.015", 600, 1),
        (1_000_000, "1", 600, 1_000_001),
    ],
)
def test_annuity_rounds_up(principal: int, rate: str, months: int, expected: int) -> None:
    result = annuity_installment(Decimal(principal), Decimal(rate), months)
    assert isinstance(result, Decimal)
    assert result == expected


@pytest.mark.parametrize(
    ("existing", "expected"),
    [(299_999, True), (300_000, True), (300_001, False)],
)
def test_ratio_compares_the_unrounded_value(existing: int, expected: bool) -> None:
    assert (
        ratio_within_limit(Decimal(existing), Decimal(100_000), Decimal(1_000_000), Decimal("0.40"))
        is expected
    )


def test_ratio_calculation_returns_a_fraction() -> None:
    assert debt_service_ratio(Decimal(2), Decimal(1), Decimal(8)) == Decimal("0.375")
