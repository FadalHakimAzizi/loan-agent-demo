"""Load and store applications with their history, in the caller's transaction."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import (
    AgentRun,
    Application,
    Decision,
    Evaluation,
    Recommendation,
    RuleResult,
    StatusChange,
)
from app.domain.rules import EvaluationResult, IdentityResult
from app.domain.status import Actor, Status


def insert_application(session: Session, application: Application) -> None:
    session.add(application)
    session.flush()


def load_application(
    session: Session, application_id: UUID, *, for_update: bool = False, nowait: bool = False
) -> Application | None:
    query = select(Application).where(Application.id == application_id)
    if for_update:
        # populate_existing: after waiting for the lock, use the values that are stored now, not the
        # ones this session may have read earlier.
        return session.scalar(
            query.with_for_update(nowait=nowait).execution_options(populate_existing=True)
        )
    return session.scalar(
        query.options(
            selectinload(Application.evaluations).selectinload(Evaluation.rule_results),
            selectinload(Application.status_changes),
            selectinload(Application.decision).selectinload(Decision.disbursement),
            selectinload(Application.agent_run).selectinload(AgentRun.steps),
            selectinload(Application.recommendation).selectinload(Recommendation.final_check),
        )
    )


def count_by_status(session: Session) -> dict[Status, int]:
    query = select(Application.status, func.count()).group_by(Application.status)
    return {status: count for status, count in session.execute(query)}


def list_applications(
    session: Session, *, status: Status | None, limit: int, offset: int
) -> list[Application]:
    """One page of applications, newest first, each with its recommendation."""
    query = (
        select(Application)
        .options(selectinload(Application.recommendation))
        # The id decides between equal times, so no row is on two pages or on none.
        .order_by(Application.submitted_at.desc(), Application.id.desc())
        .limit(limit)
        .offset(offset)
    )
    if status is not None:
        query = query.where(Application.status == status)
    return list(session.scalars(query))


def insert_status_change(
    session: Session,
    application: Application,
    *,
    from_status: Status | None,
    to_status: Status,
    changed_at: datetime,
    actor: Actor,
    officer_id: str | None = None,
    note: str | None = None,
) -> None:
    # The caller has inserted the application in this transaction or locked its row.
    previous = session.scalar(
        select(func.max(StatusChange.sequence)).where(StatusChange.application_id == application.id)
    )
    session.add(
        StatusChange(
            application=application,
            sequence=(previous or 0) + 1,
            from_status=from_status,
            to_status=to_status,
            changed_at=changed_at,
            actor=actor,
            officer_id=officer_id,
            note=note,
        )
    )


def load_final_check(session: Session, application_id: UUID) -> Evaluation | None:
    return session.scalar(
        select(Evaluation).where(
            Evaluation.application_id == application_id, Evaluation.identity_result.is_not(None)
        )
    )


def insert_evaluation(
    session: Session,
    application: Application,
    result: EvaluationResult,
    evaluated_at: datetime,
    identity_result: IdentityResult | None = None,
) -> Evaluation:
    # The caller has inserted the application in this transaction or locked its row.
    previous = session.scalar(
        select(func.max(Evaluation.sequence)).where(Evaluation.application_id == application.id)
    )
    credit = result.credit_info
    evaluation = Evaluation(
        application=application,
        sequence=(previous or 0) + 1,
        evaluated_at=evaluated_at,
        policy_version=result.policy_version,
        monthly_interest_rate=result.monthly_interest_rate,
        installment=result.installment,
        debt_service_ratio=result.debt_service_ratio,
        credit_score=credit.credit_score if credit else None,
        current_days_overdue=credit.current_days_overdue if credit else None,
        existing_monthly_installments=credit.existing_monthly_installments if credit else None,
        credit_source=credit.source if credit else None,
        outcome=result.outcome,
        identity_result=identity_result,
        rule_results=[
            RuleResult(
                rule_code=rule.rule_code,
                result=rule.result,
                compared=rule.compared,
                threshold=rule.threshold,
                reason=rule.reason,
            )
            for rule in result.rule_results
        ],
    )
    session.add(evaluation)
    return evaluation
