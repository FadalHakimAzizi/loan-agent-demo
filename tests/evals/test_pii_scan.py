"""Spec 005, user story 4: the scan finds what the masking missed, and names where."""

import uuid

import pytest
from sqlalchemy.orm import Session

from app.db.models import TraceStep
from evals.pii_scan import scan_text, scan_traces
from tests.agent.conftest import Harness
from tests.agent.fakes import ScriptedAi, submit
from tests.conftest import TABLES

NIK = "0012345678901234"


@pytest.mark.parametrize(
    ("text", "kind", "masked"),
    [
        (f"nik={NIK}", "NIK", "************1234"),
        (f'{{"nik": "{NIK}"}}', "NIK", "************1234"),
        ("call 081234567890", "phone number", "********7890"),
        ("+62 812-3456-7890", "phone number", "*********7890"),
        ("6281234567890,", "phone number", "*********7890"),
    ],
)
def test_an_identifier_is_found_and_shown_masked(text: str, kind: str, masked: str) -> None:
    (finding,) = scan_text("sample", f"first line\n{text}")
    assert (finding.place, finding.kind) == ("sample, line 2", kind)
    assert finding.masked == masked
    assert NIK not in str(finding)
    assert "3456" not in str(finding).replace(masked, "")


@pytest.mark.parametrize(
    "text",
    [
        "nik=************1234 phone ********7890",
        "9912345678901234 has 16 digits but is no synthetic NIK",
        "policy sha256:39eab17f47f2, 20000000 rupiah, 2026-11-29T03:00:58Z",
        "0812 is too short",
        "run 6c0812-3456",
        "",
    ],
)
def test_ordinary_text_is_not_reported(text: str) -> None:
    assert scan_text("sample", text) == []


def test_random_ids_are_not_phone_numbers() -> None:
    looks_like_a_phone = uuid.UUID("a0812345-6789-4000-8000-000000000000")
    ids = [looks_like_a_phone, *(uuid.uuid4() for _ in range(5000))]
    assert scan_text("ids", "\n".join(f"Agent run {i} ended" for i in ids)) == []


def test_a_leak_in_a_trace_is_found_and_named(agent: Harness, db_session: Session) -> None:
    application = agent.review(ScriptedAi(submit("refer_to_human")))
    with agent.sessions() as session:
        assert scan_traces(session) == []

    run_id = application.agent_run.id
    with agent.sessions.begin() as session:
        session.get(TraceStep, (run_id, 2)).output = {"note": [f"NIK {NIK}"]}
    with agent.sessions() as session:
        (finding,) = scan_traces(session)
    assert finding.place == f"trace of run {run_id}, step 2, output, line 1"
    assert finding.masked == "************1234"

    with agent.sessions.begin() as session:  # Otherwise the scan after this test fails it.
        session.get(TraceStep, (run_id, 2)).output = {}


def test_a_leak_in_a_recommendation_is_found(agent: Harness) -> None:
    application_id = agent.review(ScriptedAi(submit("refer_to_human"))).id
    with agent.sessions.begin() as session:
        application = session.get(type(agent.load(application_id)), application_id)
        application.recommendation.reasons = [{"text": "Hubungi 081234567890", "cites": ["R1"]}]
    with agent.sessions() as session:
        (finding,) = scan_traces(session)
    assert finding.place.startswith(f"recommendation of application {application_id}, reasons")
    with agent.sessions.begin() as session:
        application = session.get(type(agent.load(application_id)), application_id)
        application.recommendation.reasons = []


def test_the_tables_with_traces_are_emptied_after_every_test() -> None:
    assert {"trace_steps", "recommendations"} <= set(TABLES)
