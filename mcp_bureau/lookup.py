"""Load the bureau's validated fixture for use by the lookup tools."""

from decimal import Decimal
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from mcp_bureau.models import CreditProfile

DEFAULT_PROFILES_PATH = Path(__file__).with_name("profiles.json")
# Match the lending application's NUMERIC(15, 0) installment bound.
MAX_TOTAL_MONTHLY_INSTALLMENTS_RP = Decimal("999999999999999")
_PROFILE_FIXTURE = TypeAdapter(tuple[CreditProfile, ...])


class BureauFixtureError(RuntimeError):
    """Safe startup error for an unreadable or invalid fixture."""


def load_profiles(path: Path = DEFAULT_PROFILES_PATH) -> dict[str, CreditProfile]:
    """Read and validate all profiles before returning the lookup index."""
    try:
        fixture = path.read_bytes()
    except OSError:
        raise BureauFixtureError("Unable to read the bureau fixture.") from None

    try:
        profiles = _PROFILE_FIXTURE.validate_json(fixture, strict=True)
    except ValidationError:
        raise BureauFixtureError("Bureau fixture contains invalid structure or values.") from None

    if not profiles:
        raise BureauFixtureError("Bureau fixture must contain at least one profile.")

    by_nik: dict[str, CreditProfile] = {}
    for profile in profiles:
        if profile.nik in by_nik:
            raise BureauFixtureError("Bureau fixture contains duplicate synthetic NIKs.")
        total = sum(
            (Decimal(loan.monthly_installment_rp) for loan in profile.active_loans),
            start=Decimal(0),
        )
        if total > MAX_TOTAL_MONTHLY_INSTALLMENTS_RP:
            raise BureauFixtureError("Bureau fixture installment total exceeds the lending limit.")
        by_nik[profile.nik] = profile

    return by_nik
