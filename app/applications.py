"""Application intake and the internal, append-only policy evaluation step."""

import logging
from dataclasses import asdict
from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.clock import get_now
from app.db.models import Application, Evaluation
from app.db.repository import (
    insert_application,
    insert_evaluation,
    insert_status_change,
    load_application,
)
from app.domain.dates import application_date_wib
from app.domain.masking import mask_nik
from app.domain.policy import load_policy
from app.domain.rules import (
    ApplicationInput,
    CreditInfo,
    EvaluationResult,
    IdentityResult,
    evaluate,
)
from app.domain.status import Actor, Status, check_transition
from app.settings import get_settings

logger = logging.getLogger(__name__)


class ApplicationNotFound(Exception):
    """No stored application exists for the supplied reference."""


class FutureBirthDate(ValueError):
    """The birth date is later than the application date in WIB."""


def submit_application(
    session: Session, data: ApplicationInput, now: datetime
) -> tuple[Application, Evaluation]:
    application_date = application_date_wib(now)
    if data.birth_date > application_date:
        raise FutureBirthDate

    policy = load_policy(get_settings().policy_path)
    result = evaluate(data, application_date, None, policy)
    application = Application(
        **asdict(data), status="submitted", submitted_at=now, application_date=application_date
    )
    with session.begin():
        insert_application(session, application)
        insert_status_change(
            session,
            application,
            from_status=None,
            to_status="submitted",
            changed_at=now,
            actor="system",
        )
        evaluation = insert_evaluation(session, application, result, now)
        sequence = evaluation.sequence
    logger.info(
        "Application accepted: nik=%s outcome=%s sequence=%d policy_version=%s",
        mask_nik(data.nik),
        result.outcome,
        sequence,
        result.policy_version,
    )
    return application, evaluation


def change_status(
    session: Session,
    application: Application,
    target: Status,
    *,
    actor: Actor,
    now: datetime,
    officer_id: str | None = None,
    note: str | None = None,
) -> None:
    """Move a locked application to a new status and add the change to its history.

    The caller has locked the application row and commits afterwards. A change that is not in the
    transition table raises InvalidTransition before anything is written.
    """
    check_transition(application.status, target, actor)
    insert_status_change(
        session,
        application,
        from_status=application.status,
        to_status=target,
        changed_at=now,
        actor=actor,
        officer_id=officer_id,
        note=note,
    )
    application.status = target


def evaluate_application(
    session: Session,
    application_id: UUID,
    credit_info: CreditInfo | None,
    *,
    identity_result: IdentityResult | None = None,
) -> EvaluationResult:
    """Append an evaluation using the application date and the current policy, and commit it."""
    try:
        application = load_application(session, application_id, for_update=True)
        if application is None:
            raise ApplicationNotFound

        result, evaluation = append_evaluation(
            session, application, credit_info, identity_result=identity_result
        )
        sequence = evaluation.sequence
        session.commit()
    except Exception:
        session.rollback()
        raise
    logger.info("Evaluation stored: sequence=%d policy_version=%s", sequence, result.policy_version)
    return result


def append_evaluation(
    session: Session,
    application: Application,
    credit_info: CreditInfo | None,
    *,
    identity_result: IdentityResult | None = None,
) -> tuple[EvaluationResult, Evaluation]:
    """Evaluate a locked application with the current policy; the caller commits.

    An identity result marks this evaluation as the application's one final check (feature 003).
    """
    policy = load_policy(get_settings().policy_path)
    result = evaluate(
        application_input(application), application.application_date, credit_info, policy
    )
    return result, insert_evaluation(session, application, result, get_now(), identity_result)


def application_input(application: Application) -> ApplicationInput:
    return ApplicationInput(
        full_name=application.full_name,
        nik=application.nik,
        birth_date=application.birth_date,
        monthly_income=application.monthly_income,
        requested_amount=application.requested_amount,
        tenor_months=application.tenor_months,
        purpose=application.purpose,
    )


def get_application(session: Session, application_id: UUID) -> Application:
    """Read the application and its stored history in evaluation sequence order."""
    application = load_application(session, application_id)
    if application is None:
        raise ApplicationNotFound
    return application
