"""The start-up probe of the containers, and what requests leave behind (specs/007, contracts)."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api import helpers
from tests.spans import collected_spans


def test_health_answers_without_a_session_and_without_details(anonymous_client: TestClient):
    response = anonymous_client.get("/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_requests_leave_no_spans(anonymous_client: TestClient, db_session: Session):
    """Their spans would hold the address of a status page, which is all that protects it."""
    application_id = helpers.submit(db_session)
    with collected_spans() as spans:
        assert anonymous_client.get(f"/status/{application_id}").status_code == 200
        assert spans.get_finished_spans() == ()
