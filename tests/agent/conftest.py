"""A small harness that runs the real review with the stand-ins and reads the result back."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.agent.worker import AgentServices, review_next_application
from app.applications import submit_application
from app.db.models import Application, TraceStep
from app.db.repository import load_application
from app.domain.rules import ApplicationInput
from app.settings import get_settings
from tests.agent.fakes import FakeBureau, ScriptedAi
from tests.conftest import FIXED_NOW

APPLICANT = ApplicationInput(
    full_name="Budi Contoh",
    nik="0012345678901234",
    birth_date=date(1996, 5, 14),
    monthly_income=Decimal(10_000_000),
    requested_amount=Decimal(20_000_000),
    tenor_months=12,
    purpose="Modal usaha warung",
)


def attempt_steps(application: Application) -> list[TraceStep]:
    """The steps of the attempts, without the injection check that comes before them."""
    return [step for step in application.agent_run.steps if step.kind != "injection_check"]


@dataclass
class Harness:
    sessions: sessionmaker[Session]

    def submit(self, now: datetime = FIXED_NOW, **changes: object) -> UUID:
        data = ApplicationInput(**{**vars(APPLICANT), **changes})
        with self.sessions() as session:
            application, _ = submit_application(session, data, now)
            return application.id

    def services(
        self, ai: ScriptedAi | None, bureau: FakeBureau | None = None, **settings: object
    ) -> AgentServices:
        defaults = {"agent_max_runs": 2, "agent_time_limit_seconds": 20}
        return AgentServices(
            sessions=self.sessions,
            settings=get_settings().model_copy(update={**defaults, **settings}),
            open_ai=ai.open if ai else None,
            open_bureau=(bureau or FakeBureau()).open,
        )

    def review(
        self,
        ai: ScriptedAi | None,
        bureau: FakeBureau | None = None,
        *,
        application: dict[str, object] | None = None,
        **settings: object,
    ) -> Application:
        """Submit one application, review it, and return everything stored about it."""
        application_id = self.submit(**(application or {}))
        assert review_next_application(self.services(ai, bureau, **settings))
        return self.load(application_id)

    def load(self, application_id: UUID) -> Application:
        with self.sessions() as session:
            return load_application(session, application_id)


@pytest.fixture
def agent(db_engine: Engine, db_session: Session) -> Harness:
    # db_session empties the tables after the test.
    return Harness(sessionmaker(db_engine, expire_on_commit=False))
