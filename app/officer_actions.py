"""What a loan officer can do: approve or reject an application, and disburse an approved one.

Both actions lock the application row first, so two requests for one application never act on the
same old status. PostgreSQL constraints repeat the most important rules (see app/db/models.py).
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from psycopg.errors import LockNotAvailable, UniqueViolation
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.applications import ApplicationNotFound, change_status
from app.db.models import Application, Decision, Disbursement
from app.db.repository import load_application, load_final_check
from app.domain.status import Status, check_transition

logger = logging.getLogger(__name__)

OfficerDecision = Literal["approve", "reject"]
_DECISION_STATUS: dict[OfficerDecision, Status] = {"approve": "approved", "reject": "rejected"}


class ActionRefused(Exception):
    """An officer action that was refused without changing anything."""

    code: str
    message: str


class NoteRequired(ActionRefused):
    code = "note_required"
    message = "The final check did not pass. Approving against the policy needs a note."


class DifferentOfficerRequired(ActionRefused):
    code = "different_officer_required"
    message = "The officer who approved the loan cannot disburse it. A different officer must."


class AlreadyDisbursed(ActionRefused):
    code = "already_disbursed"
    message = "The application is already disbursed. No action is allowed."


class IdempotencyKeyReused(ActionRefused):
    code = "idempotency_key_reused"
    message = "This idempotency key belongs to a request for another application."


class RequestInProgress(ActionRefused):
    code = "request_in_progress"
    message = "Another request for this application is still in progress. Repeat this one later."


def decide_application(
    session: Session,
    application_id: UUID,
    *,
    action: OfficerDecision,
    officer_id: str,
    note: str | None,
    now: datetime,
) -> Decision:
    target = _DECISION_STATUS[action]
    with _rollback_on_error(session):
        application = _lock(session, application_id)
        check_transition(application.status, target, "officer")
        policy_exception = action == "approve" and approval_needs_a_note(session, application_id)
        if policy_exception and note is None:
            raise NoteRequired
        decision = Decision(
            application=application,
            decision=target,
            officer_id=officer_id,
            decided_at=now,
            note=note,
            policy_exception=policy_exception,
        )
        session.add(decision)
        change_status(
            session,
            application,
            target,
            actor="officer",
            now=now,
            officer_id=officer_id,
            note=note,
        )
        session.commit()
    logger.info(
        "Decision stored: decision=%s officer=%s policy_exception=%s",
        target,
        officer_id,
        policy_exception,
    )
    return decision


def disburse_application(
    session: Session,
    application_id: UUID,
    *,
    officer_id: str,
    idempotency_key: str,
    now: datetime,
) -> tuple[Disbursement, bool]:
    """Return the disbursement, and whether this request created it (False for a repeated key)."""
    with _rollback_on_error(session):
        application = _lock(session, application_id, nowait=True)
        approval = application.decision
        if approval and approval.decision == "approved" and approval.officer_id == officer_id:
            # Checked first, so a repeated key is no way around the four-eyes rule.
            raise DifferentOfficerRequired
        if approval and approval.disbursement:
            if approval.disbursement.idempotency_key != idempotency_key:
                raise AlreadyDisbursed
            session.rollback()  # Releases the lock; nothing was changed.
            return approval.disbursement, False
        check_transition(application.status, "disbursed", "officer")

        disbursement = Disbursement(
            approval=approval,
            officer_id=officer_id,
            amount=application.requested_amount,
            idempotency_key=idempotency_key,
            reference=f"DSB-{uuid4().hex}",
            disbursed_at=now,
        )
        session.add(disbursement)
        _flush_with_new_key(session)
        change_status(
            session, application, "disbursed", actor="officer", now=now, officer_id=officer_id
        )
        session.commit()
    logger.info("Disbursement stored: reference=%s officer=%s", disbursement.reference, officer_id)
    return disbursement, True


def approval_needs_a_note(session: Session, application_id: UUID) -> bool:
    """Approving is a policy exception unless a final check exists and passed completely."""
    final_check = load_final_check(session, application_id)
    return (
        final_check is None
        or final_check.identity_result != "match"
        or final_check.outcome != "passed"
    )


def _lock(session: Session, application_id: UUID, *, nowait: bool = False) -> Application:
    try:
        application = load_application(session, application_id, for_update=True, nowait=nowait)
    except OperationalError as exc:
        if isinstance(exc.orig, LockNotAvailable):
            raise RequestInProgress from exc
        raise
    if application is None:
        raise ApplicationNotFound
    return application


def _flush_with_new_key(session: Session) -> None:
    """Write the disbursement. The unique constraint decides who owns an idempotency key."""
    try:
        session.flush()
    except IntegrityError as exc:
        if (
            isinstance(exc.orig, UniqueViolation)
            and exc.orig.diag.constraint_name == "uq_disbursements_idempotency_key"
        ):
            raise IdempotencyKeyReused from exc
        raise


@contextmanager
def _rollback_on_error(session: Session) -> Iterator[None]:
    try:
        yield
    except Exception:
        session.rollback()
        raise
