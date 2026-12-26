"""The status history, decision, and disbursement in GET /applications/{id} (spec 004, US 4)."""

import logging
from time import perf_counter

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import Decision
from tests.api import helpers
from tests.conftest import officer_headers

AT = "2026-11-29T03:00:00Z"


def test_the_full_path_to_disbursed(client: TestClient, db_session: Session):
    application_id = helpers.pending(db_session)
    started = perf_counter()
    approved = client.post(
        f"/applications/{application_id}/decision",
        json={"decision": "approve", "note": "Dokumen lengkap"},
    )
    approved_after = perf_counter()
    refused = client.post(
        f"/applications/{application_id}/decision", json={"decision": "reject", "note": "Terlambat"}
    )
    disbursed = client.post(
        f"/applications/{application_id}/disbursement",
        headers={**officer_headers("officer-b"), "Idempotency-Key": "K1"},
    )
    finished = perf_counter()
    assert (approved.status_code, refused.status_code, disbursed.status_code) == (200, 409, 201)
    assert approved_after - started < 2
    assert finished - approved_after < 2

    detail = client.get(f"/applications/{application_id}").json()
    assert detail["status"] == "disbursed"
    assert detail["decision"] == approved.json()["decision"]
    assert detail["disbursement"] == disbursed.json()["disbursement"]

    def entry(from_status, to_status, actor, officer_id=None, note=None):
        return {
            "from_status": from_status,
            "to_status": to_status,
            "changed_at": AT,
            "actor": actor,
            "officer_id": officer_id,
            "note": note,
        }

    assert detail["status_history"] == [
        entry(None, "submitted", "system"),
        entry("submitted", "in_review", "agent"),
        entry("in_review", "pending_approval", "agent"),
        entry("pending_approval", "approved", "officer", "officer-a", "Dokumen lengkap"),
        entry("approved", "disbursed", "officer", "officer-b"),
    ]


def test_identifiers_in_a_note_are_masked_everywhere_but_stored_as_written(
    client: TestClient, db_session: Session, caplog: pytest.LogCaptureFixture
):
    note = "Cek NIK 0012345678901234, telepon 0812-3456-7890"
    application_id = helpers.pending(db_session)
    with caplog.at_level(logging.DEBUG, logger="app"):
        decided = client.post(
            f"/applications/{application_id}/decision", json={"decision": "approve", "note": note}
        )
        retrieved = client.get(f"/applications/{application_id}")

    for text in (decided.text, retrieved.text, caplog.text):
        assert "0012345678901234" not in text
        assert "0812-3456-7890" not in text
    assert "Cek NIK" not in caplog.text
    masked = decided.json()["decision"]["note"]
    assert masked.startswith("Cek NIK ************1234")
    assert retrieved.json()["decision"]["note"] == masked
    assert retrieved.json()["status_history"][-1]["note"] == masked
    assert db_session.get_one(Decision, application_id).note == note
