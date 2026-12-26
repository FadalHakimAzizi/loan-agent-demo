"""POST /applications/{id}/disbursement and the database rules behind it (spec 004, US 2 and 3)."""

from decimal import Decimal
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Disbursement
from tests.api import helpers
from tests.api.test_submit_application import APPLICATION_BODY
from tests.conftest import FIXED_NOW, officer_headers


def disburse(client: TestClient, application_id: UUID, key: str, officer_id: str = "officer-b"):
    return client.post(
        f"/applications/{application_id}/disbursement",
        headers={**officer_headers(officer_id), "Idempotency-Key": key},
    )


def error(response) -> dict[str, str]:
    [item] = response.json()["errors"]
    return item


def test_a_second_officer_disburses_the_approved_amount(client: TestClient, db_session: Session):
    application_id = helpers.approved(db_session)
    response = disburse(client, application_id, "K1")
    assert response.status_code == 201
    body = response.json()
    reference = body["disbursement"].pop("reference")
    assert reference.startswith("DSB-")
    assert body == {
        "application_id": str(application_id),
        "status": "disbursed",
        "disbursement": {
            "amount": APPLICATION_BODY["requested_amount"],
            "officer_id": "officer-b",
            "approved_by": "officer-a",
            "idempotency_key": "K1",
            "disbursed_at": "2026-11-29T03:00:00Z",
        },
    }
    assert helpers.snapshot(db_session, application_id)["disbursement"] == reference


def test_repeating_the_same_key_returns_the_original_result(
    client: TestClient, db_session: Session
):
    application_id = helpers.approved(db_session)
    first = disburse(client, application_id, "K1")
    after_first = helpers.snapshot(db_session, application_id)
    for _ in range(3):
        repeated = disburse(client, application_id, "K1")
        assert repeated.status_code == 200
        assert repeated.json() == first.json()
    assert helpers.snapshot(db_session, application_id) == after_first


def test_a_different_key_is_refused_once_disbursed(client: TestClient, db_session: Session):
    application_id = helpers.approved(db_session)
    disburse(client, application_id, "K1")
    before = helpers.snapshot(db_session, application_id)
    response = disburse(client, application_id, "K2")
    assert response.status_code == 409
    assert error(response)["code"] == "already_disbursed"
    assert "already disbursed" in error(response)["message"]
    assert helpers.snapshot(db_session, application_id) == before


def test_a_key_used_for_another_application_is_refused(client: TestClient, db_session: Session):
    disburse(client, helpers.approved(db_session), "K1")
    application_id = helpers.approved(db_session)
    before = helpers.snapshot(db_session, application_id)
    response = disburse(client, application_id, "K1")
    assert response.status_code == 409
    assert error(response)["code"] == "idempotency_key_reused"
    assert helpers.snapshot(db_session, application_id) == before
    # The refusal did not use anything up: the application can still be disbursed with a new key.
    assert disburse(client, application_id, "K2").status_code == 201


def test_a_key_from_a_refused_request_can_still_be_used(client: TestClient, db_session: Session):
    assert disburse(client, helpers.pending(db_session), "K1").status_code == 409
    assert disburse(client, helpers.approved(db_session), "K1").status_code == 201


def test_the_approving_officer_can_never_disburse(client: TestClient, db_session: Session):
    application_id = helpers.approved(db_session, officer_id="officer-a")
    before = helpers.snapshot(db_session, application_id)
    refused = disburse(client, application_id, "K1", officer_id="officer-a")
    assert refused.status_code == 403
    assert error(refused)["code"] == "different_officer_required"
    assert helpers.snapshot(db_session, application_id) == before

    disburse(client, application_id, "K1", officer_id="officer-b")
    for key in ("K1", "K2"):
        replay = disburse(client, application_id, key, officer_id="officer-a")
        assert replay.status_code == 403
        assert "DSB-" not in replay.text


@pytest.mark.parametrize("key", [None, "", "x" * 101])
def test_an_invalid_key_is_refused_before_anything_happens(
    client: TestClient, db_session: Session, key: str | None
):
    application_id = helpers.approved(db_session)
    before = helpers.snapshot(db_session, application_id)
    headers = officer_headers("officer-b") | ({} if key is None else {"Idempotency-Key": key})
    response = client.post(f"/applications/{application_id}/disbursement", headers=headers)
    assert response.status_code == 422
    assert error(response)["field"] == "idempotency-key"
    assert helpers.snapshot(db_session, application_id) == before


def test_a_key_of_100_characters_is_accepted(client: TestClient, db_session: Session):
    assert disburse(client, helpers.approved(db_session), "x" * 100).status_code == 201


@pytest.mark.parametrize("status", ["submitted", "in_review", "pending_approval", "rejected"])
def test_only_approved_applications_can_be_disbursed(
    client: TestClient, db_session: Session, status: str
):
    application_id = helpers.in_status(db_session, status)
    before = helpers.snapshot(db_session, application_id)
    response = disburse(client, application_id, "K1")
    assert response.status_code == 409
    assert error(response)["code"] == "invalid_transition"
    assert status in error(response)["message"]
    assert "Only approved applications can be disbursed." in error(response)["message"]
    assert helpers.snapshot(db_session, application_id) == before


def test_an_unknown_application_is_not_found(client: TestClient):
    for unknown in ("00000000-0000-4000-8000-000000000000", "not-a-uuid"):
        response = client.post(
            f"/applications/{unknown}/disbursement",
            headers={**officer_headers("officer-b"), "Idempotency-Key": "K1"},
        )
        assert response.status_code == 404


def direct_insert(session: Session, application_id: UUID, **changes: object) -> None:
    """Insert a disbursement without the application code, as a script or a bug could."""
    values = {
        "application_id": application_id,
        "decision": "approved",
        "approved_by": "officer-a",
        "officer_id": "officer-b",
        "amount": Decimal(20_000_000),
        "idempotency_key": "direct",
        "reference": "DSB-direct",
        "disbursed_at": FIXED_NOW,
        **changes,
    }
    session.add(Disbursement(**values))
    try:
        session.commit()
    finally:
        session.rollback()


@pytest.mark.parametrize(
    ("status", "changes", "constraint"),
    [
        ("submitted", {}, "fk_disbursements_application_id_decisions"),
        ("pending_approval", {}, "fk_disbursements_application_id_decisions"),
        ("rejected", {}, "fk_disbursements_application_id_decisions"),
        ("rejected", {"decision": "rejected"}, "ck_disbursements_only_approved"),
        ("approved", {"approved_by": "officer-c"}, "fk_disbursements_application_id_decisions"),
        ("approved", {"officer_id": "officer-a"}, "ck_disbursements_different_officer"),
        ("disbursed", {}, "pk_disbursements"),
    ],
)
def test_the_database_refuses_a_wrong_disbursement(
    db_session: Session, status: str, changes: dict[str, object], constraint: str
):
    application_id = helpers.in_status(db_session, status)
    db_session.expunge_all()
    with pytest.raises(IntegrityError, match=constraint):
        direct_insert(db_session, application_id, **changes)


def test_the_database_accepts_a_correct_disbursement(db_session: Session):
    direct_insert(db_session, helpers.in_status(db_session, "approved"))
