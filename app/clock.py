"""The current time, as a dependency, so tests can replace it with a fixed time."""

from datetime import UTC, datetime


def get_now() -> datetime:
    """Return the current time in UTC (timezone-aware)."""
    return datetime.now(UTC)
