"""User story 4: the full trace, masked, in order, and only for officers."""

import json
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.agent.ai_client import AiCallFailed
from tests.agent.conftest import APPLICANT, Harness, attempt_steps
from tests.agent.fakes import FakeBureau, ScriptedAi, call, failure, gather_facts, loans, submit

PHONE = "081234567890"


def test_every_call_is_recorded_once_and_in_order(agent: Harness, client: TestClient) -> None:
    first = [call("verify_identity"), AiCallFailed("service_error", "HTTP 503")]
    second = [*gather_facts(), submit("approve")]
    ai, bureau = ScriptedAi(*first, *second), FakeBureau()
    application = agent.review(ai, bureau)

    body = client.get(f"/applications/{application.id}").json()
    run, trace = body["agent_run"], body["agent_run"]["trace"]
    assert [step["sequence"] for step in trace] == list(range(1, len(trace) + 1))
    assert [(step["attempt"], step["kind"], step["result"]) for step in trace[:4]] == [
        (1, "injection_check", "no_sign"),
        (1, "ai_call", "ok"),
        (1, "tool_call", "match"),
        (1, "ai_call", "service_error"),
    ]
    ai_calls = [step for step in trace if step["kind"] == "ai_call"]
    assert len(ai_calls) == len(ai.requests)
    called = [step["name"] for step in trace if step["name"] in dict.fromkeys(bureau_names(bureau))]
    assert called == bureau_names(bureau)
    assert all(step["duration_ms"] >= 0 and step["started_at"] for step in trace)

    # The new messages of all AI calls of an attempt together are what the AI was sent.
    second_attempt = [step for step in ai_calls if step["attempt"] == 2]
    sent = [message for step in second_attempt for message in step["input"]["new_messages"]]
    assert sent == ai.requests[-1]

    for tokens in ("input_tokens", "cached_input_tokens", "output_tokens"):
        assert run[tokens] == sum(step[tokens] for step in [trace[0], *ai_calls])
        assert all(step[tokens] is None for step in trace if step["kind"] == "tool_call")
    assert run["input_tokens"] == 300 + 700, "The injection check and seven answers."


def bureau_names(bureau: FakeBureau) -> list[str]:
    return [name for name, _, _ in bureau.calls]


def test_the_recommendation_is_returned_with_its_source(agent: Harness, client: TestClient) -> None:
    ai = ScriptedAi(*gather_facts(), submit("approve", "Pemohon layak.", ["R1"]))
    application = agent.review(ai, FakeBureau(active=loans(4_000_000)))
    body = client.get(f"/applications/{application.id}").json()
    recommendation = body["recommendation"]
    created_at = recommendation.pop("created_at")
    assert created_at == body["agent_run"]["ended_at"]
    assert recommendation == {
        "decision": "refer_to_human",
        "source": "replaced_by_system",
        "reasons": [{"text": "Pemohon layak.", "cites": ["R1"]}],
        "original_decision": "approve",
        "replacement_reason": (
            "Rekomendasi AI untuk menyetujui diganti karena aturan R3 tidak terpenuhi."
        ),
        "failure_code": None,
        "failure_reason": None,
        "final_check_sequence": 2,
    }


def test_a_fallback_is_returned_with_its_reason(agent: Harness, client: TestClient) -> None:
    application = agent.review(None)
    recommendation = client.get(f"/applications/{application.id}").json()["recommendation"]
    assert recommendation["source"] == "system_fallback"
    assert recommendation["failure_code"] == "ai_not_configured"
    assert recommendation["failure_reason"].startswith("Layanan AI belum dikonfigurasi")
    assert recommendation["final_check_sequence"] is None


def test_before_the_run_both_parts_are_empty(agent: Harness, client: TestClient) -> None:
    body = client.get(f"/applications/{agent.submit()}").json()
    assert (body["status"], body["recommendation"], body["agent_run"]) == ("submitted", None, None)


def test_the_retrieval_needs_an_officer(agent: Harness, anonymous_client: TestClient) -> None:
    application = agent.review(ScriptedAi(submit("refer_to_human")))
    response = anonymous_client.get(f"/applications/{application.id}")
    assert response.status_code == 401
    assert "recommendation" not in response.text


@pytest.mark.parametrize("level", [logging.INFO, logging.DEBUG])
def test_no_identifier_and_no_name_is_stored_shown_or_logged(
    agent: Harness, client: TestClient, caplog: pytest.LogCaptureFixture, level: int
) -> None:
    secret = f"Budi Contoh {APPLICANT.nik} {PHONE}"
    ai = ScriptedAi(
        call("verify_identity", reasoning=f"Pemohon adalah {secret}."),
        call("verify_identity", json.dumps({"note": secret})),
        call(secret),
        *gather_facts(),
        submit("approve", f"Data {secret} sesuai.", ["R1"]),
    )
    bureau = FakeBureau(active={**loans(100_000), "message": secret})
    with caplog.at_level(level):
        application = agent.review(ai, bureau, application={"purpose": f"Untuk {secret}"})
        response = client.get(f"/applications/{application.id}")

    with agent.sessions() as session:
        stored = "\n".join(
            row[0]
            for table in ("trace_steps", "recommendations", "agent_runs")
            for row in session.execute(text(f"SELECT t::text FROM {table} t"))
        )
    shown = json.dumps(
        {key: response.json()[key] for key in ("recommendation", "agent_run")}, ensure_ascii=False
    )
    assert "Pemohon adalah [nama] ************1234 ********7890." in shown
    for place in (stored, shown):
        for value in ("budi", APPLICANT.nik, PHONE):
            assert value not in place.lower()
    assert "Budi" not in "\n".join(r.getMessage() for r in caplog.records if r.name[:3] == "app")


def test_reasoning_notes_are_kept_in_their_step_only(agent: Harness) -> None:
    ai = ScriptedAi(
        call("evaluate_policy", reasoning="Saya cek kebijakan dulu."), submit("refer_to_human")
    )
    application = agent.review(ai)
    steps = attempt_steps(application)
    assert steps[0].reasoning == "Saya cek kebijakan dulu."
    assert [step.reasoning for step in steps[1:]] == [None, None, None]
    assert "Saya cek" not in json.dumps(ai.requests)
    assert "Saya cek" not in json.dumps(application.recommendation.reasons)


def test_a_failed_tool_call_is_recorded_with_its_reason(agent: Harness) -> None:
    ai = ScriptedAi(call("get_credit_report"), submit("refer_to_human"))
    application = agent.review(ai, FakeBureau(credit=failure("not_found")))
    step = attempt_steps(application)[1]
    assert step.result == "not_found"
    assert step.output == {"message": "The bureau has no file for this applicant."}
    assert step.input == {"from_ai": "{}", "from_system": {"nik": "************1234"}}
