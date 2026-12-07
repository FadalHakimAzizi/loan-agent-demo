from datetime import UTC, date, datetime

import pytest

from app.domain.dates import add_months, age_in_completed_years, application_date_wib


@pytest.mark.parametrize(
    ("submitted_at", "expected"),
    [
        (datetime(2026, 11, 29, 16, 59, 59, tzinfo=UTC), date(2026, 11, 29)),
        (datetime(2026, 11, 29, 17, 0, tzinfo=UTC), date(2026, 11, 30)),
    ],
)
def test_wib_midnight(submitted_at: datetime, expected: date) -> None:
    assert application_date_wib(submitted_at) == expected


@pytest.mark.parametrize(
    ("birthday", "on_date", "age"),
    [
        (date(2005, 11, 29), date(2026, 11, 28), 20),
        (date(2005, 11, 29), date(2026, 11, 29), 21),
        (date(2004, 2, 29), date(2026, 2, 28), 21),
        (date(2004, 2, 29), date(2026, 3, 1), 22),
        (date(2004, 2, 29), date(2028, 2, 29), 24),
    ],
)
def test_age_in_completed_years(birthday: date, on_date: date, age: int) -> None:
    assert age_in_completed_years(birthday, on_date) == age


@pytest.mark.parametrize(
    ("start", "months", "expected"),
    [
        (date(2026, 1, 31), 1, date(2026, 2, 28)),
        (date(2028, 1, 31), 1, date(2028, 2, 29)),
        (date(2026, 11, 29), 3, date(2027, 2, 28)),
        (date(2026, 11, 29), 12, date(2027, 11, 29)),
    ],
)
def test_add_months_clamps_to_the_end_of_the_target_month(
    start: date, months: int, expected: date
) -> None:
    assert add_months(start, months) == expected
