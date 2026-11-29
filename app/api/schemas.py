"""HTTP request validation and response models for application intake."""

import re
from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from pydantic_core import PydanticCustomError

from app.db.models import Evaluation
from app.domain.limits import MAX_MONEY, MAX_TENOR_MONTHS
from app.domain.reasons import RuleValues, format_percent_number, ratio_as_percentage
from app.domain.rules import ApplicationInput

_NIK = re.compile(r"^00[0-9]{14}$")
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    nik: Annotated[str, Field(json_schema_extra={"pattern": _NIK.pattern})]
    birth_date: date
    monthly_income: Annotated[int, Field(strict=True, ge=0, le=MAX_MONEY)]
    requested_amount: Annotated[int, Field(strict=True, ge=1, le=MAX_MONEY)]
    tenor_months: Annotated[int, Field(strict=True, ge=1, le=MAX_TENOR_MONTHS)]
    purpose: Annotated[str, Field(min_length=1, max_length=500)]

    @field_validator("nik", mode="before")
    @classmethod
    def validate_nik(cls, value: object) -> object:
        if not isinstance(value, str) or _NIK.fullmatch(value) is None:
            raise PydanticCustomError("nik_format", "NIK must be 16 digits starting with 00.")
        return value

    @field_validator("birth_date", mode="before")
    @classmethod
    def parse_birth_date(cls, value: object) -> date:
        if type(value) is date:
            return value
        if isinstance(value, str) and _ISO_DATE.fullmatch(value):
            try:
                return date.fromisoformat(value)
            except ValueError:
                pass
        raise PydanticCustomError("date_format", "Birth date must be a valid YYYY-MM-DD date.")

    @field_validator("full_name", "purpose")
    @classmethod
    def reject_null_characters(cls, value: str) -> str:
        if "\x00" in value:
            raise PydanticCustomError("null_character", "Text must not contain null characters.")
        return value

    def to_domain(self) -> ApplicationInput:
        return ApplicationInput(
            full_name=self.full_name,
            nik=self.nik,
            birth_date=self.birth_date,
            monthly_income=Decimal(self.monthly_income),
            requested_amount=Decimal(self.requested_amount),
            tenor_months=self.tenor_months,
            purpose=self.purpose,
        )


class RuleOut(BaseModel):
    rule: str
    result: str
    compared: RuleValues
    threshold: RuleValues
    reason: str


class EvaluationOut(BaseModel):
    sequence: int
    policy_version: str
    installment: int
    debt_service_ratio_percent: str | None
    outcome: str
    rules: list[RuleOut]

    @classmethod
    def from_record(cls, evaluation: Evaluation) -> "EvaluationOut":
        ratio = evaluation.debt_service_ratio
        return cls(
            sequence=evaluation.sequence,
            policy_version=evaluation.policy_version,
            installment=int(evaluation.installment),
            debt_service_ratio_percent=(
                format_percent_number(ratio_as_percentage(ratio)) if ratio is not None else None
            ),
            outcome=evaluation.outcome,
            rules=[
                RuleOut(
                    rule=rule.rule_code,
                    result=rule.result,
                    compared=rule.compared,
                    threshold=rule.threshold,
                    reason=rule.reason,
                )
                for rule in evaluation.rule_results
            ],
        )


class ApplicationCreatedOut(BaseModel):
    id: UUID
    status: str
    application_date: date
    evaluation: EvaluationOut
