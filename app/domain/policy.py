"""The lending policy: loading, validation, and version (spec FR-012, FR-013).

The policy lives in a YAML file (contracts/policy-file.md). It is read and validated on every
evaluation, so a change applies to the next evaluation without a restart or a code change.
An invalid policy raises PolicyError and is never used.
"""

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator


class PolicyError(Exception):
    """The policy file is missing, unreadable, or invalid."""


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str | None = None

    min_age: int = Field(ge=0)
    max_age_at_last_installment: int = Field(ge=0)
    min_monthly_income: Decimal = Field(ge=0, decimal_places=0)
    max_debt_service_ratio: Decimal = Field(ge=0, le=1)
    min_credit_score: int = Field(ge=300, le=850)
    max_current_days_overdue: int = Field(ge=0)
    min_amount: Decimal = Field(ge=0, decimal_places=0)
    max_amount: Decimal = Field(ge=0, decimal_places=0)
    min_tenor_months: int = Field(ge=0)
    max_tenor_months: int = Field(ge=0)
    monthly_interest_rate: Decimal = Field(ge=0, le=1)

    @field_validator(
        "min_monthly_income",
        "max_debt_service_ratio",
        "min_amount",
        "max_amount",
        "monthly_interest_rate",
        mode="before",
    )
    @classmethod
    def reject_floats(cls, value: Any) -> Any:
        # YAML reads 0.40 as a float, which cannot hold every decimal exactly.
        if isinstance(value, float):
            raise ValueError('write decimal values as strings, for example "0.40"')
        return value

    @model_validator(mode="after")
    def check_ranges(self) -> Self:
        pairs = [
            ("min_age", "max_age_at_last_installment"),
            ("min_amount", "max_amount"),
            ("min_tenor_months", "max_tenor_months"),
        ]
        for low, high in pairs:
            if getattr(self, low) > getattr(self, high):
                raise ValueError(f"{low} must not be above {high}")
        return self


def load_policy(path: Path) -> Policy:
    """Read and validate the policy file. Raise PolicyError when it cannot be used."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise PolicyError(f"Policy file not found: {path}") from exc
    except UnicodeDecodeError as exc:
        raise PolicyError(f"Policy file cannot be read as UTF-8: {path}") from exc
    except OSError as exc:
        raise PolicyError(f"Policy file cannot be read: {path}") from exc

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise PolicyError(f"Policy file is not valid YAML: {exc}") from exc

    if not isinstance(data, dict):
        raise PolicyError("Policy file must contain a mapping of field names to values")

    try:
        return Policy.model_validate(data)
    except ValidationError as exc:
        problems = []
        for error in exc.errors():
            field = ".".join(str(part) for part in error["loc"]) or "policy"
            problems.append(f"{field}: {error['msg']}")
        raise PolicyError("Invalid policy: " + "; ".join(problems)) from exc


def _canonical(value: Any) -> Any:
    if isinstance(value, Decimal):
        # Strip trailing fractional zeros without rounding in the active decimal context.
        text = format(value, "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    return value


def policy_version(policy: Policy) -> str:
    """Return 'sha256:' plus 12 hex digits computed from the policy values (not the name)."""
    values = {
        field: _canonical(getattr(policy, field))
        for field in type(policy).model_fields
        if field != "name"
    }
    digest = hashlib.sha256(json.dumps(values, sort_keys=True).encode("utf-8")).hexdigest()
    return f"sha256:{digest[:12]}"
