"""User story 1: a submitted application gets a recommendation and a final check."""

from pathlib import Path

import pytest

from app.agent.submission import RULES
from app.agent.worker import review_next_application
from app.db.models import Application
from tests.agent.conftest import Harness, attempt_steps
from tests.agent.fakes import (
    FakeBureau,
    ScriptedAi,
    call,
    failure,
    gather_facts,
    loans,
    report,
    submit,
)

FIVE_TOOLS = [
    "verify_identity",
    "get_credit_report",
    "list_active_loans",
    "calculate_installment",
    "evaluate_policy",
]


def tool_steps(application: Application) -> list[tuple[str, str]]:
    steps = application.agent_run.steps
    return [(step.name, step.result) for step in steps if step.kind == "tool_call"]


def output_of(application: Application, tool: str) -> dict:
    return next(step.output for step in application.agent_run.steps if step.name == tool)


def history(application: Application) -> list[tuple[str, str]]:
    return [(change.to_status, change.actor) for change in application.status_changes]


def test_strong_history_ends_as_approve(agent: Harness) -> None:
    ai = ScriptedAi(*gather_facts(), submit("approve", "Semua aturan terpenuhi.", RULES))
    application = agent.review(ai)

    assert application.status == "pending_approval"
    recommendation = application.recommendation
    assert (recommendation.decision, recommendation.source) == ("approve", "ai")
    assert recommendation.reasons == [{"text": "Semua aturan terpenuhi.", "cites": list(RULES)}]
    assert recommendation.replacement_reason is None

    final_check = recommendation.final_check
    assert (final_check.outcome, final_check.identity_result) == ("passed", "match")
    assert (final_check.credit_score, final_check.credit_source) == (720, "bureau")
    assert final_check.current_days_overdue == 0
    assert final_check.existing_monthly_installments == 500_000

    assert tool_steps(application) == [
        ("verify_identity", "match"),
        ("get_credit_report", "found"),
        ("list_active_loans", "found"),
        ("calculate_installment", "ok"),
        ("evaluate_policy", "ok"),
        ("submit_recommendation", "accepted"),
    ]
    assert history(application) == [
        ("submitted", "system"),
        ("in_review", "system"),
        ("pending_approval", "agent"),
    ]
    run = application.agent_run
    assert (run.status, run.ended_as) == ("ended", "submitted")
    assert [tool["function"]["name"] for tool in ai.tools] == [*FIVE_TOOLS, "submit_recommendation"]


def test_a_current_delinquency_ends_as_reject(agent: Harness) -> None:
    ai = ScriptedAi(*gather_facts(), submit("reject", "Ada tunggakan berjalan.", ["R5"]))
    application = agent.review(ai, FakeBureau(active=loans(500_000, days_overdue=45)))
    recommendation = application.recommendation
    assert (recommendation.decision, recommendation.source) == ("reject", "ai")
    assert recommendation.reasons[0]["cites"] == ["R5"]
    assert recommendation.final_check.outcome == "failed"
    assert application.status == "pending_approval"


def test_a_thin_file_is_referred(agent: Harness) -> None:
    ai = ScriptedAi(*gather_facts(), submit("refer_to_human", "Skor belum ada.", ["R4"]))
    application = agent.review(ai, FakeBureau(credit=report(thin=True)))
    recommendation = application.recommendation
    assert (recommendation.decision, recommendation.source) == ("refer_to_human", "ai")
    assert recommendation.final_check.outcome == "incomplete"


def test_the_status_is_in_review_during_the_run(agent: Harness) -> None:
    application_id = agent.submit()
    seen = []

    async def look() -> object:
        seen.append(agent.load(application_id))
        return submit("refer_to_human")

    assert review_next_application(agent.services(ScriptedAi(call("verify_identity"), look)))
    (during,) = seen
    assert during.status == "in_review"
    assert during.recommendation is None
    assert (during.agent_run.status, len(attempt_steps(during))) == ("in_progress", 2)
    assert agent.load(application_id).status == "pending_approval"


def test_the_order_of_tools_is_free(agent: Harness) -> None:
    script = [
        call("evaluate_policy"),
        call("calculate_installment"),
        call("list_active_loans"),
        call("calculate_installment"),
        call("get_credit_report"),
        call("verify_identity"),
        submit("approve"),
    ]
    application = agent.review(ScriptedAi(*script))
    assert application.recommendation.decision == "approve"
    ratios = [
        step.output["debt_service_ratio_percent"]
        for step in application.agent_run.steps
        if step.name == "calculate_installment"
    ]
    assert ratios == [None, "23.34"]
    assert output_of(application, "calculate_installment")["installment"] == 1_833_600
    assert output_of(application, "evaluate_policy")["outcome"] == "incomplete"


def test_the_last_successful_answer_of_a_repeated_tool_counts(agent: Harness) -> None:
    bureau = FakeBureau(credit=[report(550), report(700), failure("temporarily_unavailable")])
    script = [call("get_credit_report")] * 2 + gather_facts() + [submit("approve")]
    application = agent.review(ScriptedAi(*script), bureau)
    results = [result for name, result in tool_steps(application) if name == "get_credit_report"]
    assert results == ["found", "found", "temporarily_unavailable"]
    assert application.recommendation.final_check.credit_score == 700
    assert application.recommendation.decision == "approve"


@pytest.mark.parametrize(
    ("skipped", "identity", "open_rules"),
    [
        ("verify_identity", "not_confirmed", set()),
        ("get_credit_report", "match", {"R4"}),
        ("list_active_loans", "match", {"R3", "R5"}),
    ],
)
def test_a_skipped_bureau_tool_leaves_its_facts_open(
    agent: Harness, skipped: str, identity: str, open_rules: set[str]
) -> None:
    script = [reply for reply in gather_facts() if reply.tool_calls[0].name != skipped]
    application = agent.review(ScriptedAi(*script, submit("refer_to_human")))
    final_check = application.recommendation.final_check
    assert final_check.identity_result == identity
    unanswered = {r.rule_code for r in final_check.rule_results if r.result == "not_evaluated"}
    assert unanswered == open_rules


def test_the_first_valid_submission_ends_the_run(agent: Harness) -> None:
    both = submit("refer_to_human")
    both.tool_calls.extend(submit("approve").tool_calls)
    ai = ScriptedAi(*gather_facts(), both, submit("approve"))
    application = agent.review(ai)
    assert application.recommendation.original_decision == "refer_to_human"
    assert ai.unused == 1
    assert tool_steps(application).count(("submit_recommendation", "accepted")) == 1


def test_every_tool_call_of_an_answer_gets_a_result(agent: Harness) -> None:
    several = call("verify_identity")
    several.tool_calls.extend(call("no_such_tool").tool_calls + call("evaluate_policy").tool_calls)
    ai = ScriptedAi(several, submit("refer_to_human"))
    agent.review(ai)
    assistant, *results = ai.requests[1][2:]
    assert assistant["role"] == "assistant"
    assert [message["role"] for message in results] == ["tool"] * 3
    assert [message["tool_call_id"] for message in results] == [
        tool_call["id"] for tool_call in assistant["tool_calls"]
    ]


def test_the_final_check_uses_the_policy_of_that_moment(agent: Harness, policy_file: Path) -> None:
    async def change_the_policy() -> object:
        text = policy_file.read_text(encoding="utf-8")
        policy_file.write_text(
            text.replace("max_amount: 50000000", "max_amount: 15000000"), encoding="utf-8"
        )
        return submit("approve")

    application = agent.review(ScriptedAi(*gather_facts(), change_the_policy))
    recommendation = application.recommendation
    before = output_of(application, "evaluate_policy")
    assert before["outcome"] == "passed"
    assert recommendation.final_check.outcome == "failed"
    assert recommendation.final_check.policy_version != before["policy_version"]
    assert recommendation.source == "replaced_by_system"
    assert "R6" in recommendation.replacement_reason
