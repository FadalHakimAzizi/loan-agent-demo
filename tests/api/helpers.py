"""Move test applications to the status a test needs, through the same functions the app uses."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.applications import change_status, evaluate_application, submit_application
from app.db.models import Application
from app.db.repository import load_application
from app.domain.rules import ApplicationInput, CreditInfo, IdentityResult
from app.domain.status import Status
from app.officer_actions import OfficerDecision, decide_application, disburse_application
from tests.api.test_submit_application import APPLICATION_BODY
from tests.conftest import FIXED_NOW

GOOD_CREDIT = CreditInfo(
    credit_score=720,
    current_days_overdue=0,
    existing_monthly_installments=Decimal(0),
    source="test",
)


def submit(session: Session, now: datetime = FIXED_NOW) -> UUID:
    body = {
        **APPLICATION_BODY,
        "birth_date": datetime.fromisoformat(APPLICATION_BODY["birth_date"]).date(),
        "monthly_income": Decimal(APPLICATION_BODY["monthly_income"]),
        "requested_amount": Decimal(APPLICATION_BODY["requested_amount"]),
    }
    application, _ = submit_application(session, ApplicationInput(**body), now)
    return application.id


def move(session: Session, application_id: UUID, target: Status) -> None:
    application = load_application(session, application_id, for_update=True)
    change_status(session, application, target, actor="agent", now=FIXED_NOW)
    session.commit()


def pending(
    session: Session,
    *,
    credit: CreditInfo | None = GOOD_CREDIT,
    identity: IdentityResult | None = "match",
) -> UUID:
    """An application waiting for an officer. identity=None means that no final check exists."""
    application_id = submit(session)
    move(session, application_id, "in_review")
    if identity is not None:
        evaluate_application(session, application_id, credit, identity_result=identity)
    move(session, application_id, "pending_approval")
    return application_id


def move_as_officer(
    session: Session, application_id: UUID, action: OfficerDecision, officer_id: str = "officer-a"
) -> None:
    decide_application(
        session, application_id, action=action, officer_id=officer_id, note=None, now=FIXED_NOW
    )


def approved(session: Session, officer_id: str = "officer-a") -> UUID:
    application_id = pending(session)
    move_as_officer(session, application_id, "approve", officer_id)
    return application_id


def in_status(session: Session, status: Status) -> UUID:
    """An application that reached the status along the normal path."""
    if status in ("submitted", "in_review"):
        application_id = submit(session)
        if status == "in_review":
            move(session, application_id, "in_review")
        return application_id
    if status == "pending_approval":
        return pending(session)
    if status == "rejected":
        application_id = pending(session)
        move_as_officer(session, application_id, "reject")
        return application_id
    application_id = approved(session)
    if status == "disbursed":
        disburse_application(
            session,
            application_id,
            officer_id="officer-b",
            idempotency_key=f"original-{application_id}",
            now=FIXED_NOW,
        )
    return application_id


def snapshot(session: Session, application_id: UUID) -> dict[str, object]:
    """Everything an officer action could change, read fresh from the database."""
    session.expire_all()
    application: Application = load_application(session, application_id)
    decision = application.decision
    result = {
        "status": application.status,
        "history": [change.to_status for change in application.status_changes],
        "decision": decision and (decision.decision, decision.officer_id, decision.note),
        "disbursement": decision and decision.disbursement and decision.disbursement.reference,
    }
    session.rollback()
    return result
