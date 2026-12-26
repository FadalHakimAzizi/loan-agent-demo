"""Evaluate all seven lending rules against one application and a policy snapshot."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.dates import add_months, age_in_completed_years
from app.domain.limits import MAX_DAYS_OVERDUE, MAX_MONEY
from app.domain.money import annuity_installment, debt_service_ratio, ratio_within_limit
from app.domain.policy import Policy, policy_version
from app.domain.reasons import RuleValues, explain_rule

type RuleStatus = Literal["pass", "fail", "not_evaluated"]
type Outcome = Literal["passed", "failed", "incomplete"]
# The identity check result recorded with the final check of an application (feature 003).
IdentityResult = Literal["match", "mismatch", "not_confirmed"]


@dataclass(frozen=True)
class ApplicationInput:
    full_name: str
    nik: str
    birth_date: date
    monthly_income: Decimal
    requested_amount: Decimal
    tenor_months: int
    purpose: str


class CreditInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    credit_score: int | None = Field(default=None, strict=True, ge=300, le=850)
    current_days_overdue: int | None = Field(default=None, strict=True, ge=0, le=MAX_DAYS_OVERDUE)
    existing_monthly_installments: Decimal | None = Field(
        default=None, ge=0, le=MAX_MONEY, decimal_places=0
    )
    source: Literal["test", "bureau"]

    @field_validator("existing_monthly_installments", mode="before")
    @classmethod
    def validate_money(cls, value: object) -> object:
        if isinstance(value, (float, bool)):
            raise ValueError("Existing monthly installments must be whole rupiah")
        return value


@dataclass(frozen=True)
class RuleResult:
    rule_code: str
    result: RuleStatus
    compared: RuleValues
    threshold: RuleValues
    reason: str


@dataclass(frozen=True)
class EvaluationResult:
    policy_version: str
    monthly_interest_rate: Decimal
    installment: Decimal
    debt_service_ratio: Decimal | None
    credit_info: CreditInfo | None
    rule_results: tuple[RuleResult, ...]
    outcome: Outcome


def _rule_result(
    code: str, passed: bool | None, compared: RuleValues, threshold: RuleValues
) -> RuleResult:
    status: RuleStatus = "not_evaluated"
    if passed is not None:
        status = "pass" if passed else "fail"
    return RuleResult(
        code, status, compared, threshold, explain_rule(code, status, compared, threshold)
    )


def _debt_check(
    income: Decimal, installment: Decimal, existing: Decimal | None, maximum: Decimal
) -> tuple[bool | None, Decimal | None]:
    if income == 0:
        return False, None
    if existing is None:
        return None, None
    return ratio_within_limit(existing, installment, income, maximum), debt_service_ratio(
        existing, installment, income
    )


def _outcome(results: tuple[RuleResult, ...]) -> Outcome:
    statuses = {result.result for result in results}
    if "fail" in statuses:
        return "failed"
    if "not_evaluated" in statuses:
        return "incomplete"
    return "passed"


def evaluate(
    data: ApplicationInput, application_date: date, credit_info: CreditInfo | None, policy: Policy
) -> EvaluationResult:
    last_installment = add_months(application_date, data.tenor_months)
    age = age_in_completed_years(data.birth_date, application_date)
    final_age = age_in_completed_years(data.birth_date, last_installment)
    installment = annuity_installment(
        data.requested_amount, policy.monthly_interest_rate, data.tenor_months
    )
    existing = credit_info.existing_monthly_installments if credit_info else None
    ratio_passed, ratio = _debt_check(
        data.monthly_income, installment, existing, policy.max_debt_service_ratio
    )
    score = credit_info.credit_score if credit_info else None
    overdue = credit_info.current_days_overdue if credit_info else None

    results = (
        _rule_result(
            "R1",
            age >= policy.min_age and final_age <= policy.max_age_at_last_installment,
            {"age_at_application": age, "age_at_last_installment": final_age},
            {"min_age": policy.min_age, "max_age": policy.max_age_at_last_installment},
        ),
        _rule_result(
            "R2",
            data.monthly_income >= policy.min_monthly_income,
            {"monthly_income": str(data.monthly_income)},
            {"min_monthly_income": str(policy.min_monthly_income)},
        ),
        _rule_result(
            "R3",
            ratio_passed,
            {"debt_service_ratio": str(ratio) if ratio is not None else None},
            {"max_debt_service_ratio": str(policy.max_debt_service_ratio)},
        ),
        _rule_result(
            "R4",
            score >= policy.min_credit_score if score is not None else None,
            {"credit_score": score},
            {"min_credit_score": policy.min_credit_score},
        ),
        _rule_result(
            "R5",
            overdue <= policy.max_current_days_overdue if overdue is not None else None,
            {"current_days_overdue": overdue},
            {"max_current_days_overdue": policy.max_current_days_overdue},
        ),
        _rule_result(
            "R6",
            policy.min_amount <= data.requested_amount <= policy.max_amount,
            {"requested_amount": str(data.requested_amount)},
            {"min_amount": str(policy.min_amount), "max_amount": str(policy.max_amount)},
        ),
        _rule_result(
            "R7",
            policy.min_tenor_months <= data.tenor_months <= policy.max_tenor_months,
            {"tenor_months": data.tenor_months},
            {
                "min_tenor_months": policy.min_tenor_months,
                "max_tenor_months": policy.max_tenor_months,
            },
        ),
    )
    return EvaluationResult(
        policy_version=policy_version(policy),
        monthly_interest_rate=policy.monthly_interest_rate,
        installment=installment,
        debt_service_ratio=ratio,
        credit_info=credit_info,
        rule_results=results,
        outcome=_outcome(results),
    )
