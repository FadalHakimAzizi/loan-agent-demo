"""Claiming, ending, and cleaning up runs in the database."""

import threading
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from app.agent.ai_client import AiCallFailed
from app.agent.loop import Failed, Submitted
from app.agent.runs import ClaimedRun, claim_next_run, end_lost_runs, finish_run
from app.agent.submission import parse_submission
from app.agent.tools import Facts
from app.agent.worker import review_next_application
from app.applications import change_status
from app.clock import get_now
from tests.agent.conftest import Harness
from tests.agent.fakes import ScriptedAi, submit
from tests.conftest import FIXED_NOW


def claim(agent: Harness, max_runs: int = 2, usage: bool = True) -> ClaimedRun | None:
    return claim_next_run(
        agent.sessions,
        now=get_now(),
        model="test-model",
        max_runs=max_runs,
        usage_allows_run=lambda: usage,
    )


def submitted(decision: str) -> Submitted:
    return Submitted(parse_submission(submit(decision).tool_calls[0].arguments), Facts())


def test_applications_are_claimed_in_order_of_submission(agent: Harness) -> None:
    amounts = {3: 3_000_000, 1: 1_000_000, 2: 2_000_000}
    for minute, amount in amounts.items():
        agent.submit(FIXED_NOW + timedelta(minutes=minute), requested_amount=Decimal(amount))
    claimed = [claim(agent, max_runs=9).application.requested_amount for _ in amounts]
    assert claimed == [1_000_000, 2_000_000, 3_000_000]
    assert claim(agent, max_runs=9) is None


def test_no_more_than_the_allowed_runs_start_at_the_same_time(agent: Harness) -> None:
    for minute in range(8):
        agent.submit(FIXED_NOW + timedelta(minutes=minute))
    together = threading.Barrier(8)

    def claim_together(_number: int) -> ClaimedRun | None:
        together.wait(timeout=10)
        return claim(agent)

    with ThreadPoolExecutor(8) as pool:
        claimed = [run for run in pool.map(claim_together, range(8)) if run]
    assert len(claimed) == 2
    assert len({run.run_id for run in claimed}) == 2

    finish_run(agent.sessions, claimed[0].run_id, Failed("internal_error"), get_now())
    assert claim(agent) is not None
    assert claim(agent) is None


def test_an_older_application_that_arrives_during_a_claim_does_not_break_the_limit(
    agent: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second claim locks another row, so only the claim lock can make it wait."""
    agent.submit()
    second: list[Future] = []

    def claim_again_before_the_commit(*args: object, **kwargs: object) -> None:
        if not second:
            agent.submit(FIXED_NOW - timedelta(minutes=1))
            second.append(pool.submit(claim, agent, max_runs=1))
            wait(second, timeout=1)
        change_status(*args, **kwargs)

    with ThreadPoolExecutor(1) as pool:
        monkeypatch.setattr("app.agent.runs.change_status", claim_again_before_the_commit)
        assert claim(agent, max_runs=1) is not None
        assert second[0].result(timeout=10) is None


def test_an_application_waits_as_submitted(agent: Harness) -> None:
    agent.submit()
    waiting = agent.submit(FIXED_NOW + timedelta(minutes=1))
    assert claim(agent, max_runs=1) is not None
    assert claim(agent, max_runs=1) is None
    assert agent.load(waiting).status == "submitted"


def test_there_is_no_second_run(agent: Harness) -> None:
    application_id = agent.submit()
    services = agent.services(ScriptedAi(submit("refer_to_human")))
    assert review_next_application(services)
    assert not review_next_application(services)
    assert agent.load(application_id).status == "pending_approval"


def test_the_usage_limit_refers_every_waiting_application_without_a_run(agent: Harness) -> None:
    waiting = [agent.submit(FIXED_NOW + timedelta(minutes=minute)) for minute in range(3)]
    services = replace(agent.services(ScriptedAi()), usage_allows_run=lambda: False)
    assert not review_next_application(services)
    for application_id in waiting:
        application = agent.load(application_id)
        assert application.status == "pending_approval"
        assert application.agent_run is None
        assert application.recommendation.decision == "refer_to_human"
        assert application.recommendation.failure_code == "usage_limit"
        assert [change.to_status for change in application.status_changes] == [
            "submitted",
            "pending_approval",
        ]


def test_the_usage_limit_does_not_block_the_second_attempt(agent: Harness) -> None:
    answers = iter([True, True, False, False])  # Claiming asks twice.
    ai = ScriptedAi(AiCallFailed("service_error", "x"), submit("refer_to_human"))
    services = replace(agent.services(ai), usage_allows_run=lambda: next(answers))
    application_id = agent.submit()
    assert review_next_application(services)
    assert agent.load(application_id).recommendation.source == "ai"


def test_a_lost_run_is_ended_after_twice_the_time_limit(agent: Harness) -> None:
    application_id = agent.submit()
    run = claim(agent)
    started = agent.load(application_id).agent_run.started_at

    early = started + timedelta(seconds=599)
    assert end_lost_runs(agent.sessions, now=early, time_limit=300) == 0
    assert agent.load(application_id).status == "in_review"

    late = started + timedelta(seconds=600)
    assert end_lost_runs(agent.sessions, now=late, time_limit=300) == 1
    application = agent.load(application_id)
    assert application.status == "pending_approval"
    assert application.recommendation.failure_code == "interrupted"
    assert application.agent_run.ended_as == "failed"

    # The lost run comes back late: its result is no longer used.
    finish_run(agent.sessions, run.run_id, submitted("approve"), late)
    application = agent.load(application_id)
    assert application.recommendation.failure_code == "interrupted"
    assert len(application.status_changes) == 3
    assert len(application.evaluations) == 1


def test_a_worker_ends_lost_runs_before_it_claims(agent: Harness) -> None:
    lost = agent.submit()
    claim_next_run(
        agent.sessions,
        now=get_now() - timedelta(hours=1),
        model="test-model",
        max_runs=1,
        usage_allows_run=lambda: True,
    )
    waiting = agent.submit(FIXED_NOW + timedelta(minutes=1))
    ai = ScriptedAi(submit("refer_to_human"))
    assert review_next_application(agent.services(ai, agent_max_runs=1))
    assert agent.load(lost).recommendation.failure_code == "interrupted"
    assert agent.load(waiting).recommendation.source == "ai"


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_the_outcome_is_stored_completely_or_not_at_all(
    agent: Harness, monkeypatch: pytest.MonkeyPatch, decision: str
) -> None:
    application_id = agent.submit()
    run = claim(agent)

    def fail(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("the last step fails")

    with monkeypatch.context() as broken:
        broken.setattr("app.agent.runs.change_status", fail)
        with pytest.raises(RuntimeError):
            finish_run(agent.sessions, run.run_id, submitted(decision), get_now())
    application = agent.load(application_id)
    assert application.status == "in_review"
    assert application.recommendation is None
    assert application.agent_run.status == "in_progress"
    assert len(application.evaluations) == 1
