"""HTTP request validation and response models for applications and officer actions."""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from pydantic_core import PydanticCustomError

from app.db.models import (
    AgentRun,
    Application,
    Decision,
    Disbursement,
    Evaluation,
    Recommendation,
    StatusChange,
)
from app.domain.limits import MAX_MONEY, MAX_TENOR_MONTHS
from app.domain.masking import mask_nik, mask_text
from app.domain.reasons import RuleValues, format_percent_number, ratio_as_percentage
from app.domain.recommendation import FAILURE_REASONS
from app.domain.rules import ApplicationInput

_NIK = re.compile(r"^00[0-9]{14}$")
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _without_null_characters(value: str) -> str:
    if "\x00" in value:  # PostgreSQL cannot store it.
        raise PydanticCustomError("null_character", "Text must not contain null characters.")
    return value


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
        return _without_null_characters(value)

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


class CreditOut(BaseModel):
    credit_score: int | None
    current_days_overdue: int | None
    existing_monthly_installments: int | None
    source: str


class EvaluationDetailOut(EvaluationOut):
    evaluated_at: datetime
    credit: CreditOut | None

    @classmethod
    def from_record(cls, evaluation: Evaluation) -> "EvaluationDetailOut":
        credit = None
        if evaluation.credit_source is not None:
            existing = evaluation.existing_monthly_installments
            credit = CreditOut(
                credit_score=evaluation.credit_score,
                current_days_overdue=evaluation.current_days_overdue,
                existing_monthly_installments=int(existing) if existing is not None else None,
                source=evaluation.credit_source,
            )
        return cls(
            **EvaluationOut.from_record(evaluation).model_dump(),
            evaluated_at=evaluation.evaluated_at,
            credit=credit,
        )


class DecidingRuleOut(BaseModel):
    rule: str
    result: str
    reason: str


class LatestEvaluationOut(BaseModel):
    sequence: int
    outcome: str
    deciding_rules: list[DecidingRuleOut]

    @classmethod
    def from_record(cls, evaluation: Evaluation) -> "LatestEvaluationOut":
        deciding_result = {"failed": "fail", "incomplete": "not_evaluated"}.get(evaluation.outcome)
        return cls(
            sequence=evaluation.sequence,
            outcome=evaluation.outcome,
            deciding_rules=[
                DecidingRuleOut(rule=rule.rule_code, result=rule.result, reason=rule.reason)
                for rule in evaluation.rule_results
                if rule.result == deciding_result
            ],
        )


class DecisionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    note: Annotated[str | None, Field(max_length=500)] = None

    @field_validator("note")
    @classmethod
    def treat_a_blank_note_as_none(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return _without_null_characters(value)


class DecisionOut(BaseModel):
    decision: str
    officer_id: str
    decided_at: datetime
    note: str | None
    policy_exception: bool

    @classmethod
    def from_record(cls, decision: Decision) -> "DecisionOut":
        return cls(
            decision=decision.decision,
            officer_id=decision.officer_id,
            decided_at=decision.decided_at,
            note=_masked_note(decision.note),
            policy_exception=decision.policy_exception,
        )


class DecisionResultOut(BaseModel):
    application_id: UUID
    status: str
    decision: DecisionOut


class DisbursementOut(BaseModel):
    reference: str
    amount: int
    officer_id: str
    approved_by: str
    idempotency_key: str
    disbursed_at: datetime

    @classmethod
    def from_record(cls, disbursement: Disbursement) -> "DisbursementOut":
        return cls(
            reference=disbursement.reference,
            amount=int(disbursement.amount),
            officer_id=disbursement.officer_id,
            approved_by=disbursement.approved_by,
            idempotency_key=disbursement.idempotency_key,
            disbursed_at=disbursement.disbursed_at,
        )


class DisbursementResultOut(BaseModel):
    application_id: UUID
    status: str
    disbursement: DisbursementOut


class StatusChangeOut(BaseModel):
    from_status: str | None
    to_status: str
    changed_at: datetime
    actor: str
    officer_id: str | None
    note: str | None

    @classmethod
    def from_record(cls, change: StatusChange) -> "StatusChangeOut":
        return cls(
            from_status=change.from_status,
            to_status=change.to_status,
            changed_at=change.changed_at,
            actor=change.actor,
            officer_id=change.officer_id,
            note=_masked_note(change.note),
        )


def _masked_note(note: str | None) -> str | None:
    return mask_text(note) if note is not None else None


class ReasonOut(BaseModel):
    text: str
    cites: list[str]


class RecommendationOut(BaseModel):
    decision: str
    source: str
    reasons: list[ReasonOut]
    original_decision: str | None
    replacement_reason: str | None
    failure_code: str | None
    failure_reason: str | None
    final_check_sequence: int | None
    created_at: datetime

    @classmethod
    def from_record(cls, recommendation: Recommendation) -> "RecommendationOut":
        code = recommendation.failure_code
        final_check = recommendation.final_check
        return cls(
            decision=recommendation.decision,
            source=recommendation.source,
            reasons=[ReasonOut(**reason) for reason in recommendation.reasons],
            original_decision=recommendation.original_decision,
            replacement_reason=recommendation.replacement_reason,
            failure_code=code,
            failure_reason=FAILURE_REASONS[code] if code else None,
            final_check_sequence=final_check.sequence if final_check else None,
            created_at=recommendation.created_at,
        )


class TraceStepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    sequence: int
    attempt: int
    kind: str
    name: str
    result: str
    input: dict[str, Any]
    output: dict[str, Any]
    reasoning: str | None
    started_at: datetime
    duration_ms: int
    input_tokens: int | None
    cached_input_tokens: int | None
    output_tokens: int | None


class AgentRunOut(BaseModel):
    status: str
    ended_as: str | None
    model: str
    started_at: datetime
    ended_at: datetime | None
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    trace: list[TraceStepOut]

    @classmethod
    def from_record(cls, run: AgentRun) -> "AgentRunOut":
        return cls(
            status=run.status,
            ended_as=run.ended_as,
            model=run.model,
            started_at=run.started_at,
            ended_at=run.ended_at,
            input_tokens=run.input_tokens,
            cached_input_tokens=run.cached_input_tokens,
            output_tokens=run.output_tokens,
            trace=[TraceStepOut.model_validate(step) for step in run.steps],
        )


class InjectionCheckOut(BaseModel):
    result: str
    checked_at: datetime


class ApplicationOut(BaseModel):
    id: UUID
    status: str
    latest_evaluation: LatestEvaluationOut | None
    full_name: str
    nik_masked: str
    birth_date: date
    monthly_income: int
    requested_amount: int
    tenor_months: int
    purpose: str
    submitted_at: datetime
    application_date: date
    evaluations: list[EvaluationDetailOut]
    injection_check: InjectionCheckOut | None
    recommendation: RecommendationOut | None
    agent_run: AgentRunOut | None
    decision: DecisionOut | None
    disbursement: DisbursementOut | None
    status_history: list[StatusChangeOut]

    @classmethod
    def from_record(cls, application: Application) -> "ApplicationOut":
        evaluations = application.evaluations
        decision = application.decision
        disbursement = decision.disbursement if decision else None
        recommendation = application.recommendation
        run = application.agent_run
        return cls(
            id=application.id,
            status=application.status,
            latest_evaluation=(
                LatestEvaluationOut.from_record(evaluations[-1]) if evaluations else None
            ),
            full_name=mask_text(application.full_name),
            nik_masked=mask_nik(application.nik),
            birth_date=application.birth_date,
            monthly_income=int(application.monthly_income),
            requested_amount=int(application.requested_amount),
            tenor_months=application.tenor_months,
            purpose=mask_text(application.purpose),
            submitted_at=application.submitted_at,
            application_date=application.application_date,
            evaluations=[EvaluationDetailOut.from_record(evaluation) for evaluation in evaluations],
            injection_check=(
                InjectionCheckOut(
                    result=application.injection_check, checked_at=application.injection_checked_at
                )
                if application.injection_check
                else None
            ),
            recommendation=(
                RecommendationOut.from_record(recommendation) if recommendation else None
            ),
            agent_run=AgentRunOut.from_record(run) if run else None,
            decision=DecisionOut.from_record(decision) if decision else None,
            disbursement=DisbursementOut.from_record(disbursement) if disbursement else None,
            status_history=[
                StatusChangeOut.from_record(change) for change in application.status_changes
            ],
        )
