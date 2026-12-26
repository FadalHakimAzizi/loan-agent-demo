"""Parallel disbursement requests, each with its own database session (spec 004, SC-001)."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Disbursement
from app.db.repository import load_application
from app.officer_actions import ActionRefused, RequestInProgress, disburse_application
from tests.api import helpers
from tests.conftest import FIXED_NOW

APPLICATIONS = 6
REQUESTS_PER_APPLICATION = 20  # 120 requests in total


def test_parallel_requests_create_one_disbursement_per_application(
    db_session: Session, db_engine: Engine
):
    application_ids = [helpers.approved(db_session) for _ in range(APPLICATIONS)]
    new_session = sessionmaker(db_engine, expire_on_commit=False)

    def attempt(request: tuple[UUID, int]) -> str:
        application_id, number = request
        # Half of the requests repeat one key, the other half each use their own.
        key = f"{application_id}-{0 if number % 2 == 0 else number}"
        with new_session() as session:
            try:
                _, created = disburse_application(
                    session,
                    application_id,
                    officer_id="officer-b",
                    idempotency_key=key,
                    now=FIXED_NOW,
                )
            except ActionRefused as refused:
                return refused.code
            return "created" if created else "replayed"

    requests = [
        (id_, number) for number in range(REQUESTS_PER_APPLICATION) for id_ in application_ids
    ]
    with ThreadPoolExecutor(12) as pool:
        outcomes = Counter(pool.map(attempt, requests))

    assert sum(outcomes.values()) == 120
    assert outcomes["created"] == APPLICATIONS
    assert set(outcomes) <= {"created", "replayed", "already_disbursed", "request_in_progress"}
    per_application = db_session.execute(
        select(Disbursement.application_id, func.count()).group_by(Disbursement.application_id)
    ).all()
    assert sorted(per_application) == sorted((id_, 1) for id_ in application_ids)


def test_one_key_sent_for_many_applications_at_once_pays_only_one(
    db_session: Session, db_engine: Engine
):
    application_ids = [helpers.approved(db_session) for _ in range(APPLICATIONS)]
    new_session = sessionmaker(db_engine, expire_on_commit=False)

    def attempt(application_id: UUID) -> str:
        with new_session() as session:
            try:
                disburse_application(
                    session,
                    application_id,
                    officer_id="officer-b",
                    idempotency_key="shared-key",
                    now=FIXED_NOW,
                )
            except ActionRefused as refused:
                return refused.code
            return "created"

    with ThreadPoolExecutor(APPLICATIONS) as pool:
        outcomes = Counter(pool.map(attempt, application_ids))
    assert outcomes == {"created": 1, "idempotency_key_reused": APPLICATIONS - 1}


def test_a_request_during_another_one_is_told_to_repeat_later(
    db_session: Session, db_engine: Engine
):
    application_id = helpers.approved(db_session)
    with sessionmaker(db_engine)() as first_request:
        load_application(first_request, application_id, for_update=True)
        with pytest.raises(RequestInProgress):
            disburse_application(
                db_session,
                application_id,
                officer_id="officer-b",
                idempotency_key="K1",
                now=FIXED_NOW,
            )
        first_request.rollback()

    _, created = disburse_application(
        db_session, application_id, officer_id="officer-b", idempotency_key="K1", now=FIXED_NOW
    )
    assert created
