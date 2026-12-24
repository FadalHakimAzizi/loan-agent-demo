"""Load validated profiles and resolve synthetic credit bureau lookups."""

from asyncio import sleep
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from mcp_bureau.models import (
    CreditProfile,
    CreditReportFound,
    IdentityMatch,
    LookupArguments,
    LookupFailure,
    normalize_name,
)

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


def _invalid_request(error: ValidationError) -> LookupFailure:
    fields = {
        item["loc"]
        for item in error.errors(include_input=False, include_context=False, include_url=False)
    }
    if ("nik",) in fields:
        message = "NIK must contain exactly 16 ASCII digits and start with 00."
    elif ("full_name",) in fields:
        message = "A full name with text is required."
    else:
        message = "A request must contain only a NIK and full name."
    return LookupFailure(result="invalid_request", message=message)


class BureauLookup:
    """Look up applicants using the bureau's validated profile index."""

    def __init__(self, profiles: Mapping[str, CreditProfile]) -> None:
        self._profiles = profiles

    async def verify_identity(self, arguments: object) -> IdentityMatch | LookupFailure:
        profile = await self._resolve_profile(arguments)
        if isinstance(profile, LookupFailure):
            return profile
        return IdentityMatch(result="match", message="Identity matched.")

    async def get_credit_report(self, arguments: object) -> CreditReportFound | LookupFailure:
        profile = await self._resolve_profile(arguments)
        if isinstance(profile, LookupFailure):
            return profile
        report = profile.report
        message = "Thin credit file found." if report.thin_file else "Credit report found."
        return CreditReportFound(result="found", message=message, data=report)

    async def _resolve_profile(self, arguments: object) -> CreditProfile | LookupFailure:
        try:
            request = LookupArguments.model_validate(arguments)
        except ValidationError as error:
            return _invalid_request(error)

        profile = self._profiles.get(request.nik)
        if profile is None:
            return LookupFailure(result="not_found", message="No bureau profile was found.")
        if request.full_name != normalize_name(profile.registered_name):
            return LookupFailure(result="identity_mismatch", message="Identity did not match.")
        if profile.category == "temporarily_unavailable":
            return LookupFailure(
                result="temporarily_unavailable", message="The bureau is temporarily unavailable."
            )
        if profile.delay_seconds is not None:
            await sleep(profile.delay_seconds)
        return profile
