"""POST /applications/{id}/decision (spec 004, User Stories 1 and 3)."""

from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.repository import load_application
from app.domain.rules import CreditInfo
from app.domain.status import InvalidTransition
from app.officer_actions import decide_application
from tests.api import helpers
from tests.conftest import FIXED_NOW, officer_headers

OVERDUE = CreditInfo(
    credit_score=720, current_days_overdue=45, existing_monthly_installments=0, source="test"
)
THIN_FILE = CreditInfo(
    credit_score=None, current_days_overdue=0, existing_monthly_installments=0, source="test"
)


def decide(client: TestClient, application_id: UUID, decision: str, **body: object):
    return client.post(
        f"/applications/{application_id}/decision", json={"decision": decision, **body}
    )


def error(response) -> dict[str, str]:
    [item] = response.json()["errors"]
    return item


def test_approve_with_a_note_after_a_passed_final_check(client: TestClient, db_session: Session):
    application_id = helpers.pending(db_session)
    response = decide(client, application_id, "approve", note="Dokumen lengkap")
    assert response.status_code == 200
    assert response.json() == {
        "application_id": str(application_id),
        "status": "approved",
        "decision": {
            "decision": "approved",
            "officer_id": "officer-a",
            "decided_at": "2026-11-29T03:00:00Z",
            "note": "Dokumen lengkap",
            "policy_exception": False,
        },
    }
    assert helpers.snapshot(db_session, application_id) == {
        "status": "approved",
        "history": ["submitted", "in_review", "pending_approval", "approved"],
        "decision": ("approved", "officer-a", "Dokumen lengkap"),
        "disbursement": None,
    }


def test_reject_without_a_note(client: TestClient, db_session: Session):
    application_id = helpers.pending(db_session)
    response = decide(client, application_id, "reject")
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert response.json()["decision"]["note"] is None
    assert response.json()["decision"]["policy_exception"] is False


@pytest.mark.parametrize(
    ("credit", "identity"),
    [
        pytest.param(OVERDUE, "match", id="policy failed"),
        pytest.param(THIN_FILE, "match", id="policy incomplete"),
        pytest.param(helpers.GOOD_CREDIT, "mismatch", id="identity mismatch"),
        pytest.param(helpers.GOOD_CREDIT, "not_confirmed", id="identity not confirmed"),
        pytest.param(None, None, id="no final check"),
    ],
)
def test_approving_against_the_policy_needs_a_note(
    client: TestClient, db_session: Session, credit: CreditInfo | None, identity: str | None
):
    application_id = helpers.pending(db_session, credit=credit, identity=identity)
    before = helpers.snapshot(db_session, application_id)

    for body in ({}, {"note": None}, {"note": "   "}):
        refused = decide(client, application_id, "approve", **body)
        assert refused.status_code == 422
        assert error(refused)["code"] == "note_required"
        assert error(refused)["field"] == "note"
    assert helpers.snapshot(db_session, application_id) == before

    accepted = decide(client, application_id, "approve", note="Ada penjamin.")
    assert accepted.status_code == 200
    assert accepted.json()["decision"]["policy_exception"] is True


def test_rejecting_against_the_policy_needs_no_note(client: TestClient, db_session: Session):
    application_id = helpers.pending(db_session, credit=OVERDUE)
    assert decide(client, application_id, "reject").status_code == 200


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"decision": "approve", "note": "x" * 501}, "note"),
        ({"decision": "approve", "note": "a\x00b"}, "note"),
        ({"decision": "refer"}, "decision"),
        ({}, "decision"),
        ({"decision": "approve", "amount": 1}, "amount"),
    ],
)
def test_invalid_bodies_are_refused(
    client: TestClient, db_session: Session, body: dict[str, object], field: str
):
    application_id = helpers.pending(db_session)
    before = helpers.snapshot(db_session, application_id)
    response = client.post(f"/applications/{application_id}/decision", json=body)
    assert response.status_code == 422
    assert error(response)["field"] == field
    assert helpers.snapshot(db_session, application_id) == before


def test_a_note_of_500_characters_is_accepted(client: TestClient, db_session: Session):
    application_id = helpers.pending(db_session)
    assert decide(client, application_id, "approve", note="x" * 500).status_code == 200


@pytest.mark.parametrize("decision", ["approve", "reject"])
@pytest.mark.parametrize("status", ["submitted", "in_review", "approved", "rejected", "disbursed"])
def test_a_decision_is_refused_in_every_other_status(
    client: TestClient, db_session: Session, status: str, decision: str
):
    application_id = helpers.in_status(db_session, status)
    before = helpers.snapshot(db_session, application_id)
    response = decide(client, application_id, decision, note="Alasan")
    assert response.status_code == 409
    assert error(response)["code"] == "invalid_transition"
    assert status in error(response)["message"]
    assert helpers.snapshot(db_session, application_id) == before


def test_an_unknown_application_is_not_found(client: TestClient):
    for unknown in ("00000000-0000-4000-8000-000000000000", "not-a-uuid"):
        response = client.post(f"/applications/{unknown}/decision", json={"decision": "reject"})
        assert response.status_code == 404
        assert error(response)["code"] == "not_found"


def test_only_the_first_of_two_simultaneous_decisions_counts(
    db_session: Session, db_engine: Engine
):
    application_id = helpers.pending(db_session)
    new_session = sessionmaker(db_engine, expire_on_commit=False)

    def attempt(officer_id: str, action: str) -> str:
        with new_session() as session:
            try:
                decide_application(
                    session,
                    application_id,
                    action=action,
                    officer_id=officer_id,
                    note=None,
                    now=FIXED_NOW,
                )
            except InvalidTransition:
                return "refused"
            return "accepted"

    with ThreadPoolExecutor(2) as pool:
        outcomes = pool.map(attempt, ["officer-a", "officer-b"], ["approve", "reject"])
        assert sorted(outcomes) == ["accepted", "refused"]
    assert len(helpers.snapshot(db_session, application_id)["history"]) == 4


def test_a_decision_uses_the_stored_status_not_one_read_earlier(
    db_session: Session, db_engine: Engine
):
    application_id = helpers.pending(db_session)
    with sessionmaker(db_engine, expire_on_commit=False)() as session:
        read_earlier = load_application(session, application_id)
        helpers.move_as_officer(db_session, application_id, "reject")
        assert read_earlier.status == "pending_approval"
        with pytest.raises(InvalidTransition):
            decide_application(
                session,
                application_id,
                action="approve",
                officer_id="officer-b",
                note=None,
                now=FIXED_NOW,
            )


def test_the_officer_in_the_headers_is_recorded(client: TestClient, db_session: Session):
    application_id = helpers.pending(db_session)
    response = client.post(
        f"/applications/{application_id}/decision",
        json={"decision": "approve"},
        headers=officer_headers("officer-b"),
    )
    assert response.json()["decision"]["officer_id"] == "officer-b"
