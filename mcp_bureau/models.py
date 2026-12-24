"""Typed records for bureau fixtures, arguments, and results."""

import unicodedata
from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

# Match the storage bounds used by the lending credit assessment.
MAX_DAYS_OVERDUE = 2_147_483_647  # PostgreSQL INTEGER
MAX_TOTAL_MONTHLY_INSTALLMENTS_RP = 999_999_999_999_999  # NUMERIC(15, 0)
SLOW_PROFILE_DELAY_SECONDS = 11
SYNTHETIC_NIK_PATTERN = r"^00[0-9]{14}$"

type ProfileCategory = Literal[
    "strong_history",
    "thin_file",
    "past_delinquency",
    "current_delinquency",
    "high_existing_debt",
    "borderline",
    "temporarily_unavailable",
    "slow_answer",
]


def normalize_name(name: str) -> str:
    """Normalize case, punctuation, and redundant spaces while keeping word boundaries."""
    without_punctuation = "".join(
        character
        for character in name.casefold()
        if not unicodedata.category(character).startswith("P")
    )
    return " ".join(without_punctuation.split())


class _BureauRecord(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, hide_input_in_errors=True)


class LookupArguments(_BureauRecord):
    nik: str = Field(pattern=SYNTHETIC_NIK_PATTERN)
    full_name: str

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, name: str) -> str:
        normalized_name = normalize_name(name)
        if not normalized_name:
            raise ValueError("A full name must contain text after normalization.")
        return normalized_name


class IdentityMatch(_BureauRecord):
    result: Literal["match"]
    message: str


class LookupFailure(_BureauRecord):
    result: Literal["not_found", "identity_mismatch", "invalid_request", "temporarily_unavailable"]
    message: str


class CreditReport(_BureauRecord):
    score: int | None = Field(ge=300, le=850)
    thin_file: bool
    file_age_months: int = Field(ge=0)
    late_payments_24m: int = Field(ge=0)
    worst_delinquency_days_24m: int = Field(ge=0)
    report_date: date

    @model_validator(mode="after")
    def validate_credit_history(self) -> Self:
        if self.thin_file:
            counts = (self.file_age_months, self.late_payments_24m, self.worst_delinquency_days_24m)
            if self.score is not None or any(counts):
                raise ValueError("A thin credit file must have no score and zero history counts.")
        elif self.score is None:
            raise ValueError("A regular credit file requires a score.")
        return self


class CreditReportFound(_BureauRecord):
    result: Literal["found"]
    message: str
    data: CreditReport


class ActiveLoan(_BureauRecord):
    lender: str = Field(pattern=r"\S")
    outstanding_balance_rp: int = Field(ge=0)
    monthly_installment_rp: int = Field(ge=0)
    status: Literal["current", "overdue"]
    current_days_overdue: int = Field(ge=0, le=MAX_DAYS_OVERDUE)

    @model_validator(mode="after")
    def validate_status(self) -> Self:
        if (self.status == "overdue") != (self.current_days_overdue > 0):
            raise ValueError("Only overdue loans have positive current overdue days.")
        return self


class ActiveLoanList(_BureauRecord):
    loans: tuple[ActiveLoan, ...] = Field(max_length=5)
    total_monthly_installments_rp: int = Field(ge=0, le=MAX_TOTAL_MONTHLY_INSTALLMENTS_RP)
    max_current_days_overdue: int = Field(ge=0, le=MAX_DAYS_OVERDUE)


class ActiveLoansFound(_BureauRecord):
    result: Literal["found"]
    message: str
    data: ActiveLoanList


class CreditProfile(_BureauRecord):
    nik: str = Field(pattern=SYNTHETIC_NIK_PATTERN)
    registered_name: str
    category: ProfileCategory
    report: CreditReport
    active_loans: tuple[ActiveLoan, ...] = Field(max_length=5)
    delay_seconds: int | None = None

    @field_validator("registered_name")
    @classmethod
    def validate_registered_name(cls, name: str) -> str:
        if not normalize_name(name):
            raise ValueError("A registered name must contain text after normalization.")
        return name

    @model_validator(mode="after")
    def validate_category_fields(self) -> Self:
        if self.category == "thin_file" and not self.report.thin_file:
            raise ValueError("A thin-file profile requires a thin credit report.")
        if self.category == "slow_answer":
            if self.delay_seconds != SLOW_PROFILE_DELAY_SECONDS:
                raise ValueError("The slow-answer profile must use the reserved delay.")
        elif "delay_seconds" in self.model_fields_set:
            raise ValueError("Only the slow-answer profile declares a delay.")
        return self


IDENTITY_RESPONSE = TypeAdapter(IdentityMatch | LookupFailure)
CREDIT_REPORT_RESPONSE = TypeAdapter(CreditReportFound | LookupFailure)
ACTIVE_LOANS_RESPONSE = TypeAdapter(ActiveLoansFound | LookupFailure)
