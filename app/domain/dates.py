"""Calendar dates and ages used by the lending policy."""

from calendar import monthrange
from datetime import date, datetime
from zoneinfo import ZoneInfo

WIB = ZoneInfo("Asia/Jakarta")


def application_date_wib(accepted_at: datetime) -> date:
    return accepted_at.astimezone(WIB).date()


def age_in_completed_years(birth_date: date, on_date: date) -> int:
    before_birthday = (on_date.month, on_date.day) < (birth_date.month, birth_date.day)
    return on_date.year - birth_date.year - before_birthday


def add_months(start: date, months: int) -> date:
    extra_years, month = divmod(start.month - 1 + months, 12)
    year = start.year + extra_years
    month += 1
    day = min(start.day, monthrange(year, month)[1])
    return date(year, month, day)
