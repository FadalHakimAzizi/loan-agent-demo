"""Insert applications and append evaluations within the caller's transaction."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Application, Evaluation, RuleResult
from app.domain.rules import EvaluationResult


def insert_application(session: Session, application: Application) -> None:
    session.add(application)
    session.flush()


def load_application(
    session: Session, application_id: UUID, *, for_update: bool = False
) -> Application | None:
    query = select(Application).where(Application.id == application_id)
    if for_update:
        return session.scalar(query.with_for_update())
    return session.scalar(
        query.options(selectinload(Application.evaluations).selectinload(Evaluation.rule_results))
    )


def insert_evaluation(
    session: Session, application: Application, result: EvaluationResult, evaluated_at: datetime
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
