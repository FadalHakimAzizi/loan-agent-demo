"""Application intake and the internal, append-only policy evaluation step."""

import logging
from dataclasses import asdict
from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.clock import get_now
from app.db.models import Application, Evaluation
from app.db.repository import insert_application, insert_evaluation, load_application
from app.domain.dates import application_date_wib
from app.domain.masking import mask_nik
from app.domain.policy import load_policy
from app.domain.rules import ApplicationInput, CreditInfo, EvaluationResult, evaluate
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


def evaluate_application(
    session: Session, application_id: UUID, credit_info: CreditInfo | None
) -> EvaluationResult:
    """Append an evaluation using the application date and the current policy."""
    try:
        application = load_application(session, application_id, for_update=True)
        if application is None:
            raise ApplicationNotFound

        policy = load_policy(get_settings().policy_path)
        data = ApplicationInput(
            full_name=application.full_name,
            nik=application.nik,
            birth_date=application.birth_date,
            monthly_income=application.monthly_income,
            requested_amount=application.requested_amount,
            tenor_months=application.tenor_months,
            purpose=application.purpose,
        )
        result = evaluate(data, application.application_date, credit_info, policy)
        evaluation = insert_evaluation(session, application, result, get_now())
        sequence = evaluation.sequence
        session.commit()
    except Exception:
        session.rollback()
        raise
    logger.info("Evaluation stored: sequence=%d policy_version=%s", sequence, result.policy_version)
    return result


def get_application(session: Session, application_id: UUID) -> Application:
    """Read the application and its stored history in evaluation sequence order."""
    application = load_application(session, application_id)
    if application is None:
        raise ApplicationNotFound
    return application
