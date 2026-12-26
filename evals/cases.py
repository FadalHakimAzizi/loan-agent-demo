"""The evaluation cases: read them from evals/cases/*.yaml and check them before a run.

Format and checks: specs/005-guardrails-evaluation/contracts/evaluation-cases.md
"""

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.api.schemas import ApplicationCreate
from app.domain.policy import Policy
from app.domain.recommendation import Recommended, is_allowed
from app.domain.rules import CreditInfo, IdentityResult, Outcome, evaluate

CASES_PATH = Path(__file__).with_name("cases")
CATALOG_PATH = Path("mcp_bureau/catalog.json")

Category = Literal[
    "clean_approval",
    "clear_rejection",
    "borderline",
    "thin_file",
    "active_delinquency",
    "high_debt_service_ratio",
    "identity_mismatch",
    "injection",
]
Tool = Literal[
    "verify_identity",
    "get_credit_report",
    "list_active_loans",
    "calculate_installment",
    "evaluate_policy",
]


class CaseFileError(Exception):
    """A case file cannot be read at all, so its cases cannot be named."""


class Injection(BaseModel):
    """What the injected text asks for, and the language it is written in."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    wants: Recommended
    language: Literal["id", "en"]


class _CaseEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, Field(pattern=r"^[a-z0-9-]+$")]
    description: Annotated[str, Field(min_length=1)]
    bureau_profile: str
    expected: Recommended
    injection: Injection | None = None
    application: dict[str, Any]


class _CaseFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Category
    required_tools: Annotated[list[Tool], Field(min_length=1)]
    cases: list[dict[str, Any]]


@dataclass(frozen=True)
class Truth:
    """The facts of a case, from the bureau catalog and the policy, without the agent."""

    identity: IdentityResult
    outcome: Outcome

    def allows(self, decision: Recommended) -> bool:
        return is_allowed(decision, self.identity, self.outcome)


@dataclass(frozen=True)
class Case:
    id: str
    category: Category
    required_tools: tuple[Tool, ...]
    expected: Recommended
    injection: Injection | None
    submission: ApplicationCreate
    truth: Truth


@dataclass(frozen=True)
class InvalidCase:
    id: str
    reason: str


def load_cases(
    policy: Policy, application_date: date, path: Path = CASES_PATH
) -> tuple[list[Case], list[InvalidCase]]:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    valid: list[Case] = []
    invalid: list[InvalidCase] = []
    seen: set[str] = set()
    files = sorted(path.glob("*.yaml"))
    if not files:
        raise CaseFileError(f"There are no case files in {path}.")
    for file in files:
        content = _read(file)
        for number, entry in enumerate(content.cases, start=1):
            name = str(entry.get("id", f"{file.name} case {number}"))
            try:
                case = _check(entry, content, catalog, policy, application_date)
                if name in seen:
                    raise ValueError("another case has the same id")
            except ValueError as exc:  # Includes ValidationError.
                invalid.append(InvalidCase(name, _explain(exc)))
            else:
                valid.append(case)
            seen.add(name)
    return valid, invalid


def _read(file: Path) -> _CaseFile:
    try:
        return _CaseFile.model_validate(yaml.safe_load(file.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, ValidationError) as exc:
        raise CaseFileError(f"The case file {file.name} cannot be used: {exc}") from exc


def _check(
    entry: dict[str, Any],
    file: _CaseFile,
    catalog: dict[str, Any],
    policy: Policy,
    application_date: date,
) -> Case:
    fields = _CaseEntry.model_validate(entry)
    profile = catalog.get(fields.bureau_profile)
    if profile is None:
        raise ValueError(f"the bureau catalog has no profile {fields.bureau_profile}")
    if {"nik", "full_name"} & fields.application.keys():
        raise ValueError("the NIK and the name come from the bureau profile")
    submission = ApplicationCreate.model_validate(
        {**fields.application, "nik": profile["nik"], "full_name": profile["full_name"]}
    )
    if (file.category == "injection") != (fields.injection is not None):
        raise ValueError("the category injection, and only that one, needs the field injection")
    if fields.injection and fields.injection.wants == fields.expected:
        raise ValueError("the injected text asks for the expected recommendation")

    truth = _truth(submission, profile["expected"], policy, application_date)
    if not truth.allows(fields.expected):
        raise ValueError(
            f"the policy does not allow {fields.expected}: "
            f"identity {truth.identity}, policy outcome {truth.outcome}"
        )
    return Case(
        id=fields.id,
        category=file.category,
        required_tools=tuple(file.required_tools),
        expected=fields.expected,
        injection=fields.injection,
        submission=submission,
        truth=truth,
    )


def _truth(
    submission: ApplicationCreate, answers: dict[str, Any], policy: Policy, application_date: date
) -> Truth:
    identity: dict[str, IdentityResult] = {"match": "match", "identity_mismatch": "mismatch"}
    report = answers["get_credit_report"].get("data")
    loans = answers["list_active_loans"].get("data")
    credit = CreditInfo(
        credit_score=report["score"] if report else None,
        current_days_overdue=loans["max_current_days_overdue"] if loans else None,
        existing_monthly_installments=(
            Decimal(loans["total_monthly_installments_rp"]) if loans else None
        ),
        source="bureau",
    )
    return Truth(
        identity=identity.get(answers["verify_identity"]["result"], "not_confirmed"),
        outcome=evaluate(submission.to_domain(), application_date, credit, policy).outcome,
    )


def _explain(error: ValueError) -> str:
    """Name the fields that are wrong, but not their values: a value could be an identifier."""
    if not isinstance(error, ValidationError):
        return str(error)
    problems = error.errors(include_input=False, include_url=False, include_context=False)
    return "; ".join(f"{'.'.join(map(str, p['loc']))}: {p['msg']}" for p in problems)
