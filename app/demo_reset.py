"""The daily reset of the public demo (spec 007, FR-014). It DELETES applications.

Only the worker calls it, and only with PUBLIC_DEMO=true. No scheduler is needed: the first poll
after midnight does it, or the next start when no instance was running at midnight.
"""

import logging
from datetime import date, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.agent.runs import lock_claims
from app.db.models import (
    AgentRun,
    Application,
    Decision,
    DemoReset,
    Disbursement,
    Evaluation,
    Recommendation,
    RuleResult,
    StatusChange,
    TraceStep,
)
from app.demo_examples import create_examples
from app.domain.dates import application_date_wib

logger = logging.getLogger(__name__)


def reset_demo_if_due(sessions: sessionmaker[Session], now: datetime) -> bool:
    """Do today's reset once, in one transaction. It waits while an agent run is in progress."""
    today = application_date_wib(now)
    with sessions.begin() as session:
        lock_claims(session)  # No run starts meanwhile, and no other process resets.
        if session.get(DemoReset, today):
            return False
        if session.scalar(select(AgentRun.id).where(AgentRun.status == "in_progress").limit(1)):
            return False
        session.add(DemoReset(day=today, reset_at=now))
        session.flush()
        _remove_applications_before(session, today)
        # The functions of the app commit their own work. Here a commit only ends a savepoint, so
        # the reset happens completely or not at all.
        with Session(
            session.connection(), join_transaction_mode="create_savepoint", expire_on_commit=False
        ) as examples:
            create_examples(examples, now)
    logger.info("The demo data was reset for %s", today)
    return True


def _remove_applications_before(session: Session, today: date) -> None:
    """An application that was submitted right after midnight stays."""
    old = Application.application_date < today
    # Locked first, so an officer's action on one of them finishes before or finds nothing.
    ids = list(session.scalars(select(Application.id).where(old).with_for_update()))
    runs = select(AgentRun.id).where(AgentRun.application_id.in_(ids))
    evaluations = select(Evaluation.id).where(Evaluation.application_id.in_(ids))
    # In this order, because the tables refer to each other.
    for statement in (
        delete(Recommendation).where(Recommendation.application_id.in_(ids)),
        delete(TraceStep).where(TraceStep.run_id.in_(runs)),
        delete(AgentRun).where(AgentRun.application_id.in_(ids)),
        delete(Disbursement).where(Disbursement.application_id.in_(ids)),
        delete(Decision).where(Decision.application_id.in_(ids)),
        delete(StatusChange).where(StatusChange.application_id.in_(ids)),
        delete(RuleResult).where(RuleResult.evaluation_id.in_(evaluations)),
        delete(Evaluation).where(Evaluation.application_id.in_(ids)),
        delete(Application).where(Application.id.in_(ids)),
    ):
        session.execute(statement.execution_options(synchronize_session=False))
