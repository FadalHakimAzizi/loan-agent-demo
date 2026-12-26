"""Officer endpoints need a known officer with their own key (spec 004, User Story 5)."""

import json
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.settings import get_settings
from tests.api import helpers
from tests.api.test_submit_application import APPLICATION_BODY
from tests.conftest import OFFICER_KEYS, officer_headers

KEY_A, KEY_B = OFFICER_KEYS["officer-a"], OFFICER_KEYS["officer-b"]
WRONG_HEADERS = [
    pytest.param({}, id="no headers"),
    pytest.param({"X-Officer-Id": "officer-a"}, id="no key"),
    pytest.param({"X-Officer-Key": KEY_A}, id="no officer"),
    pytest.param({"X-Officer-Id": "officer-z", "X-Officer-Key": KEY_A}, id="unknown officer"),
    pytest.param({"X-Officer-Id": "officer-b", "X-Officer-Key": KEY_A}, id="another's key"),
    pytest.param({"X-Officer-Id": "officer-a", "X-Officer-Key": KEY_A + "x"}, id="wrong key"),
    pytest.param({"X-Officer-Id": "officer-a", "X-Officer-Key": ""}, id="empty key"),
    pytest.param({"X-Officer-Id": "officer-a", "X-Officer-Key": b"k\xe9y"}, id="not ASCII"),
]


def requests_to(client: TestClient, application_id: UUID | str, headers: dict):
    url = f"/applications/{application_id}"
    yield client.get(url, headers=headers)
    yield client.post(f"{url}/decision", json={"decision": "reject"}, headers=headers)
    yield client.post(f"{url}/disbursement", headers={**headers, "Idempotency-Key": "K1"})


@pytest.mark.parametrize("headers", WRONG_HEADERS)
def test_nothing_changes_or_is_revealed_without_a_known_officer(
    anonymous_client: TestClient, db_session: Session, headers: dict
):
    pending_id = helpers.pending(db_session)
    approved_id = helpers.approved(db_session)
    before = [helpers.snapshot(db_session, id_) for id_ in (pending_id, approved_id)]

    bodies = set()
    for id_ in (pending_id, approved_id, uuid4(), "not-a-uuid"):
        for response in requests_to(anonymous_client, id_, headers):
            assert response.status_code == 401
            bodies.add(response.text)
    invalid_body = anonymous_client.post(f"/applications/{pending_id}/decision", json={"x": 1})
    no_key = anonymous_client.post(f"/applications/{approved_id}/disbursement")
    bodies |= {invalid_body.text, no_key.text}

    [body] = bodies  # The same answer every time.
    assert json.loads(body)["errors"][0]["code"] == "officer_not_recognized"
    assert [helpers.snapshot(db_session, id_) for id_ in (pending_id, approved_id)] == before


def test_each_officer_is_accepted_with_their_own_key(
    anonymous_client: TestClient, db_session: Session
):
    application_id = helpers.pending(db_session)
    for officer_id in OFFICER_KEYS:
        response = anonymous_client.get(
            f"/applications/{application_id}", headers=officer_headers(officer_id)
        )
        assert response.status_code == 200


def test_every_officer_request_is_refused_when_no_officers_are_configured(
    anonymous_client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("OFFICER_KEYS", "{}")
    get_settings.cache_clear()
    application_id = helpers.pending(db_session)
    for response in requests_to(anonymous_client, application_id, officer_headers("officer-a")):
        assert response.status_code == 401


def test_applicants_can_still_submit(anonymous_client: TestClient):
    assert anonymous_client.post("/applications", json=APPLICATION_BODY).status_code == 201
