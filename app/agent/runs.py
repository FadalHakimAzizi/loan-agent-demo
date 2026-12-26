"""Agent runs in the database: claim a waiting application, end its run, clean up lost runs.

PostgreSQL is the queue: a submitted application is waiting. Every function here is one transaction.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.agent.loop import Failed, Submitted
from app.applications import append_evaluation, application_input, change_status
from app.db.models import AgentRun, Application, Recommendation, TraceStep
from app.db.repository import load_application
from app.domain.masking import Redactor
from app.domain.policy import PolicyError
from app.domain.recommendation import (
    FailureCode,
    InjectionFlag,
    is_allowed,
    replacement_reason,
)
from app.domain.rules import ApplicationInput

logger = logging.getLogger(__name__)

# Any fixed number: whoever holds this lock is the only one that claims an application.
_CLAIM_LOCK = 3_003_003


@dataclass(frozen=True)
class ClaimedRun:
    run_id: UUID
    application_id: UUID
    application: ApplicationInput
    application_date: date


def lock_claims(session: Session) -> None:
    """Make counting and claiming one step for all workers of all processes, until the commit."""
    session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _CLAIM_LOCK})


def claim_next_run(
    sessions: sessionmaker[Session],
    *,
    now: datetime,
    model: str,
    max_runs: int,
    usage_allows_run: Callable[[], bool],
) -> ClaimedRun | None:
    """Start the run of the application that has waited longest, if a run may start now."""
    waiting = (
        select(Application)
        .where(Application.status == "submitted")
        .order_by(Application.submitted_at, Application.id)
        .with_for_update()
    )
    with sessions.begin() as session:
        lock_claims(session)
        application = session.scalar(waiting.limit(1))
        if application is None:
            return None
        if not usage_allows_run():
            # No run takes place, so these applications do not wait for a free place (FR-007).
            for refused in session.scalars(waiting).all():
                refer_to_human(session, refused, None, "usage_limit", now)
            return None
        in_progress = session.scalar(
            select(func.count()).select_from(AgentRun).where(AgentRun.status == "in_progress")
        )
        # Asked again: a run may have ended, and used up the budget, since the first question.
        if in_progress >= max_runs or not usage_allows_run():
            return None
        run = AgentRun(application=application, status="in_progress", model=model, started_at=now)
        session.add(run)
        change_status(session, application, "in_review", actor="system", now=now)
        session.flush()
        return ClaimedRun(
            run.id, application.id, application_input(application), application.application_date
        )


def store_injection_check(
    sessions: sessionmaker[Session], run_id: UUID, flag: InjectionFlag, now: datetime
) -> None:
    with sessions.begin() as session:
        _, application = _lock_run(session, run_id)
        _flag_once(application, flag, now)


def finish_run(
    sessions: sessionmaker[Session], run_id: UUID, outcome: Submitted | Failed, now: datetime
) -> None:
    """Store the outcome once. A run that was already ended stays as it is."""
    try:
        with sessions.begin() as session:
            run, application = _lock_run(session, run_id)
            if run.status == "ended":
                return
            if isinstance(outcome, Failed):
                refer_to_human(session, application, run, outcome.code, now)
            else:
                _recommend(session, application, run, outcome, now)
    except PolicyError:
        # The policy file is invalid at this moment, so there is no final check to rely on.
        logger.exception("The final check of an agent run was not possible")
        finish_run(sessions, run_id, Failed("policy_unavailable"), now)


def end_lost_runs(sessions: sessionmaker[Session], *, now: datetime, time_limit: float) -> int:
    """End runs that have been in progress for twice the time limit of an attempt (FR-020)."""
    started_before = now - timedelta(seconds=2 * time_limit)
    with sessions() as session:
        lost = session.scalars(
            select(AgentRun.id).where(
                AgentRun.status == "in_progress", AgentRun.started_at <= started_before
            )
        ).all()
    for run_id in lost:
        logger.warning("Ending a lost agent run: %s", run_id)
        finish_run(sessions, run_id, Failed("interrupted"), now)
    return len(lost)


def _lock_run(session: Session, run_id: UUID) -> tuple[AgentRun, Application]:
    application_id = session.scalar(select(AgentRun.application_id).where(AgentRun.id == run_id))
    application = load_application(session, application_id, for_update=True)
    run = session.scalar(select(AgentRun).where(AgentRun.id == run_id))
    return run, application


def _recommend(
    session: Session, application: Application, run: AgentRun, outcome: Submitted, now: datetime
) -> None:
    facts, submission = outcome.facts, outcome.submission
    check, evaluation = append_evaluation(
        session, application, facts.credit_info(), identity_result=facts.identity
    )
    clean = Redactor(application.full_name)
    recommendation = Recommendation(
        application=application,
        run_id=run.id,
        decision=submission.decision,
        source="ai",
        original_decision=submission.decision,
        reasons=clean.data([reason.model_dump() for reason in submission.reasons]),
        final_check=evaluation,
        created_at=now,
    )
    if not is_allowed(submission.decision, facts.identity, check.outcome):
        recommendation.decision = "refer_to_human"
        recommendation.source = "replaced_by_system"
        recommendation.replacement_reason = replacement_reason(
            submission.decision, facts.identity, check.rule_results
        )
    session.add(recommendation)
    _flag_once(application, "not_checked", now)
    _end(session, run, "submitted", now)
    change_status(session, application, "pending_approval", actor="agent", now=now)


def refer_to_human(
    session: Session,
    application: Application,
    run: AgentRun | None,
    code: FailureCode,
    now: datetime,
) -> None:
    """The system's own recommendation when there is none of the AI; the caller commits."""
    session.add(
        Recommendation(
            application=application,
            run_id=run.id if run else None,
            decision="refer_to_human",
            source="system_fallback",
            reasons=[],
            failure_code=code,
            created_at=now,
        )
    )
    _flag_once(application, "not_checked", now)
    if run is not None:
        _end(
            session, run, "limit_reached" if code in ("step_limit", "time_limit") else "failed", now
        )
    change_status(session, application, "pending_approval", actor="system", now=now)


def _flag_once(application: Application, flag: InjectionFlag, now: datetime) -> None:
    if application.injection_check is None:
        application.injection_check = flag
        application.injection_checked_at = now


def _end(session: Session, run: AgentRun, ended_as: str, now: datetime) -> None:
    totals = session.execute(
        select(
            func.coalesce(func.sum(TraceStep.input_tokens), 0),
            func.coalesce(func.sum(TraceStep.cached_input_tokens), 0),
            func.coalesce(func.sum(TraceStep.output_tokens), 0),
        ).where(TraceStep.run_id == run.id)
    ).one()
    run.input_tokens, run.cached_input_tokens, run.output_tokens = totals
    run.status = "ended"
    run.ended_as = ended_as
    run.ended_at = now
