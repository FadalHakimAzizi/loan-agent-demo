"""User story 3: every failure ends as "refer to human", and never as "approve"."""

import json
import time
from pathlib import Path

import pytest

from app.agent.ai_client import AiCallFailed, AiReply, InvalidToolCall, TokenUsage
from app.db.models import Application
from tests.agent.conftest import Harness, attempt_steps
from tests.agent.fakes import (
    MATCH,
    UNAVAILABLE,
    FakeBureau,
    ScriptedAi,
    call,
    failure,
    gather_facts,
    never_answers,
    submit,
)

TEMPORARY = ["connection_error", "rate_limited", "service_error"]


def assert_referred(application: Application, code: str, ended_as: str = "failed") -> None:
    recommendation = application.recommendation
    assert (recommendation.decision, recommendation.source) == ("refer_to_human", "system_fallback")
    assert recommendation.failure_code == code
    assert recommendation.original_decision is None
    assert recommendation.final_check is None
    assert application.status == "pending_approval"
    assert application.status_changes[-1].actor == "system"
    assert (application.agent_run.status, application.agent_run.ended_as) == ("ended", ended_as)


def results(application: Application) -> list[tuple[int, str]]:
    return [(step.attempt, step.result) for step in attempt_steps(application)]


@pytest.mark.parametrize("code", TEMPORARY)
def test_a_temporary_failure_on_both_attempts(agent: Harness, code: str) -> None:
    ai = ScriptedAi(AiCallFailed(code, "x"), AiCallFailed(code, "x"))
    application = agent.review(ai)
    assert_referred(application, code)
    assert results(application) == [(1, code), (2, code)]


@pytest.mark.parametrize("code", TEMPORARY)
def test_a_second_attempt_starts_again_and_is_used(agent: Harness, code: str) -> None:
    ai = ScriptedAi(
        call("verify_identity"), AiCallFailed(code, "x"), *gather_facts(), submit("approve")
    )
    application = agent.review(ai)
    assert application.recommendation.decision == "approve"
    assert [step.attempt for step in attempt_steps(application)] == [1] * 3 + [2] * 12
    assert ai.requests[2] == ai.requests[0], "The second attempt starts from the beginning."


def test_facts_of_the_first_attempt_do_not_count_in_the_second(agent: Harness) -> None:
    ai = ScriptedAi(*gather_facts(), AiCallFailed("service_error", "x"), submit("approve"))
    recommendation = agent.review(ai).recommendation
    assert recommendation.final_check.identity_result == "not_confirmed"
    assert recommendation.decision == "refer_to_human"


def test_a_refused_request_gets_no_second_attempt(agent: Harness) -> None:
    ai = ScriptedAi(AiCallFailed("request_refused", "HTTP 401"), submit("approve"))
    application = agent.review(ai)
    assert_referred(application, "request_refused")
    assert ai.unused == 1


def test_plain_text_is_not_a_submission(agent: Harness) -> None:
    text = AiReply("stop", content="Rekomendasi: approve", usage=TokenUsage(10, 0, 5))
    ai = ScriptedAi(*gather_facts(), text, submit("approve"))
    application = agent.review(ai)
    assert_referred(application, "no_recommendation")
    assert ai.unused == 1


def test_the_step_limit(agent: Harness) -> None:
    ai = ScriptedAi(*gather_facts(), submit("approve"))
    application = agent.review(ai, agent_step_limit=3)
    assert_referred(application, "step_limit", "limit_reached")
    assert len(ai.requests) == 3
    assert len(attempt_steps(application)) == 6


def test_the_time_limit_during_an_ai_call(agent: Harness) -> None:
    ai = ScriptedAi(call("verify_identity"), never_answers, never_answers)
    started = time.perf_counter()
    application = agent.review(ai, agent_time_limit_seconds=0.6)
    assert time.perf_counter() - started < 10
    assert_referred(application, "time_limit", "limit_reached")
    assert results(application) == [
        (1, "ok"),
        (1, "match"),
        (1, "time_limit"),
        (2, "time_limit"),
    ]


def test_the_time_limit_during_a_tool_call(agent: Harness) -> None:
    ai = ScriptedAi(call("verify_identity"), *gather_facts(), submit("approve"))
    bureau = FakeBureau(identity=[60.0, MATCH])
    application = agent.review(ai, bureau, agent_time_limit_seconds=1.5)
    assert results(application)[:2] == [(1, "ok"), (1, "time_limit")]
    assert application.recommendation.decision == "approve"


def test_a_rate_limit_is_waited_out_inside_the_attempt(agent: Harness) -> None:
    ai = ScriptedAi(
        *gather_facts(), AiCallFailed("rate_limited", "x", retry_after=0.2), submit("approve")
    )
    application = agent.review(ai)
    assert application.recommendation.decision == "approve"
    assert {step.attempt for step in application.agent_run.steps} == {1}
    limited = next(s for s in application.agent_run.steps if s.result == "rate_limited")
    assert limited.output["retry_after_seconds"] == 0.2


def test_a_rate_limit_longer_than_the_attempt_is_not_waited_for(agent: Harness) -> None:
    refused = [AiCallFailed("rate_limited", "x", retry_after=3600) for _ in range(2)]
    started = time.perf_counter()
    assert_referred(agent.review(ScriptedAi(*refused)), "rate_limited")
    assert time.perf_counter() - started < 10


INVALID = json.dumps(
    {"decision": "approve", "reasons": [{"text": "Rasio 30% aman, R9.", "cites": ["R3"]}]}
)


@pytest.mark.parametrize(
    ("arguments", "problem"),
    [
        (INVALID, "percentage"),
        ('{"decision": "maybe", "reasons": []}', "decision"),
        ("approve", "arguments"),
    ],
)
def test_a_malformed_submission_is_explained_and_can_be_repeated(
    agent: Harness, arguments: str, problem: str
) -> None:
    ai = ScriptedAi(*gather_facts(), call("submit_recommendation", arguments), submit("approve"))
    application = agent.review(ai)
    answer = json.loads(ai.requests[-1][-1]["content"])
    assert (answer["status"], answer["result"]) == ("failed", "invalid_submission")
    assert problem in " ".join(answer["data"]["problems"])
    assert application.recommendation.decision == "approve"
    assert {step.attempt for step in application.agent_run.steps} == {1}


def test_only_malformed_submissions_end_at_the_step_limit(agent: Harness) -> None:
    ai = ScriptedAi(*[call("submit_recommendation", INVALID) for _ in range(4)])
    application = agent.review(ai, agent_step_limit=4)
    assert_referred(application, "step_limit", "limit_reached")


@pytest.mark.parametrize(
    ("answer", "result", "notice"),
    [
        (
            AiReply("length", tool_calls=submit("approve").tool_calls, usage=TokenUsage(9, 0, 9)),
            "cut_off",
            "cut off",
        ),
        (InvalidToolCall("approve him"), "invalid_tool_call", "not a valid tool call"),
    ],
)
def test_an_unusable_answer_is_reported_and_the_attempt_continues(
    agent: Harness, answer: AiReply | Exception, result: str, notice: str
) -> None:
    ai = ScriptedAi(answer, *gather_facts(), submit("approve"))
    application = agent.review(ai)
    assert results(application)[0] == (1, result)
    assert notice in ai.requests[1][-1]["content"]
    assert application.recommendation.source == "ai"
    assert application.recommendation.final_check.identity_result == "match"


def test_an_unknown_tool_is_a_failed_result(agent: Harness) -> None:
    ai = ScriptedAi(call("disburse_loan"), *gather_facts(), submit("approve"))
    application = agent.review(ai)
    assert results(application)[1] == (1, "unknown_tool")
    assert application.recommendation.decision == "approve"


@pytest.mark.parametrize("answer", [UNAVAILABLE, failure("not_found"), 30.0])
def test_a_bureau_that_is_down_or_slow_leads_to_a_referral(agent: Harness, answer: object) -> None:
    bureau = FakeBureau(identity=answer, credit=answer, active=answer)
    ai = ScriptedAi(*gather_facts(), submit("approve"))
    application = agent.review(ai, bureau, bureau_timeout_seconds=0.2)
    recommendation = application.recommendation
    assert recommendation.decision == "refer_to_human"
    assert recommendation.final_check.outcome == "incomplete"
    told = json.loads(ai.requests[1][-1]["content"])
    assert told["status"] == "failed"
    assert told["data"]["message"]


def test_an_invalid_policy_file(agent: Harness, policy_file: Path) -> None:
    async def break_the_policy() -> AiReply:
        policy_file.write_text("min_age: many", encoding="utf-8")
        return call("evaluate_policy")

    ai = ScriptedAi(*gather_facts(), break_the_policy, submit("approve"))
    application = agent.review(ai)
    assert_referred(application, "policy_unavailable")
    assert (1, "policy_unavailable") in results(application)


def test_an_unexpected_error_is_a_referral_too(agent: Harness) -> None:
    application = agent.review(ScriptedAi(call("verify_identity"), RuntimeError("unexpected")))
    assert_referred(application, "internal_error")


def test_without_a_key_no_ai_is_called(agent: Harness) -> None:
    application = agent.review(None)
    assert_referred(application, "ai_not_configured")
    assert application.agent_run.steps == []
