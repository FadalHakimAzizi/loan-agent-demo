"""The daily reset and its example applications (specs/007, FR-014)."""

import threading
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent import worker
from app.agent.worker import review_next_application
from app.db.models import Application, DemoReset, Disbursement
from app.db.repository import list_applications
from app.demo_examples import EXAMPLES
from app.demo_reset import reset_demo_if_due
from app.officer_actions import approval_needs_a_note
from mcp_bureau.lookup import load_profiles
from tests.agent.conftest import Harness
from tests.agent.fakes import ScriptedAi, gather_facts, submit
from tests.api import helpers
from tests.conftest import FIXED_NOW, UsageStore

MIDNIGHT = FIXED_NOW.replace(hour=17, minute=0)  # The start of 30 November in WIB.


def applications(agent: Harness) -> list[Application]:
    with agent.sessions() as session:
        ids = session.scalars(select(Application.id)).all()
    return [agent.load(application_id) for application_id in ids]


def names(agent: Harness) -> set[str]:
    return {application.full_name for application in applications(agent)}


def test_the_reset_leaves_only_the_examples(agent: Harness, db_session: Session) -> None:
    for status in ("submitted", "pending_approval", "approved", "rejected", "disbursed"):
        helpers.in_status(db_session, status)
    reviewed = agent.submit()
    while review_next_application(agent.services(None)):
        pass
    assert agent.load(reviewed).agent_run.steps == []

    assert reset_demo_if_due(agent.sessions, MIDNIGHT)
    assert names(agent) == {example.full_name for example in EXAMPLES}


def test_a_run_with_steps_is_removed_too(agent: Harness) -> None:
    agent.review(ScriptedAi(*gather_facts(), submit("approve")))
    assert reset_demo_if_due(agent.sessions, MIDNIGHT)
    assert len(applications(agent)) == len(EXAMPLES)


def test_it_happens_once_a_day_at_midnight_in_western_indonesia(agent: Harness) -> None:
    assert reset_demo_if_due(agent.sessions, FIXED_NOW)
    first = {application.id for application in applications(agent)}
    assert not reset_demo_if_due(agent.sessions, MIDNIGHT - timedelta(seconds=1))
    assert {application.id for application in applications(agent)} == first
    assert reset_demo_if_due(agent.sessions, MIDNIGHT)
    assert not {application.id for application in applications(agent)} & first
    assert not reset_demo_if_due(agent.sessions, MIDNIGHT + timedelta(hours=23))
    with agent.sessions() as session:
        days = session.scalars(select(DemoReset.day).order_by(DemoReset.day)).all()
    assert [str(day) for day in days] == ["2026-11-29", "2026-11-30"]


def test_an_application_from_right_after_midnight_stays(agent: Harness) -> None:
    old = agent.submit(MIDNIGHT - timedelta(seconds=1))
    new = agent.submit(MIDNIGHT)
    assert reset_demo_if_due(agent.sessions, MIDNIGHT + timedelta(seconds=1))
    ids = {application.id for application in applications(agent)}
    assert new in ids
    assert old not in ids


def test_it_waits_for_a_run_that_is_in_progress(agent: Harness) -> None:
    agent.submit()

    async def reset_during_the_run():
        assert not reset_demo_if_due(agent.sessions, MIDNIGHT)
        return submit("refer_to_human")

    assert review_next_application(agent.services(ScriptedAi(reset_during_the_run)))
    assert [application.status for application in applications(agent)] == ["pending_approval"]
    assert reset_demo_if_due(agent.sessions, MIDNIGHT)


def test_a_reset_that_fails_changes_nothing(
    agent: Harness, policy_file: Path, public_demo: UsageStore
) -> None:
    kept = agent.submit()
    text = policy_file.read_text(encoding="utf-8")
    policy_file.write_text("broken", encoding="utf-8")
    services = agent.services(None, public_demo=True)
    worker._reset_demo(services)  # It logs the problem, and the worker goes on.
    assert [application.id for application in applications(agent)] == [kept]
    policy_file.write_text(text, encoding="utf-8")
    worker._reset_demo(services)
    assert kept not in {application.id for application in applications(agent)}


def test_two_processes_reset_once(agent: Harness) -> None:
    results: list[bool] = []
    threads = [
        threading.Thread(target=lambda: results.append(reset_demo_if_due(agent.sessions, MIDNIGHT)))
        for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert sorted(results) == [False, False, False, True]
    assert len(applications(agent)) == len(EXAMPLES)


def test_the_examples_show_every_state_without_an_invented_ai_answer(agent: Harness) -> None:
    reset_demo_if_due(agent.sessions, FIXED_NOW)
    found = {application.full_name: application for application in applications(agent)}
    assert {name: application.status for name, application in found.items()} == {
        "Contoh Riwayat Kuat": "submitted",
        "Contoh Tunggakan Berjalan": "pending_approval",
        "Contoh Riwayat Kuat Dua": "approved",
        "Contoh Cicilan Tinggi Satu": "rejected",
        "Contoh Batas Skor Tepat": "disbursed",
    }
    assert found["Contoh Riwayat Kuat Dua"].decision.officer_id == "officer-a"
    for application in found.values():
        assert application.agent_run is None
        if application.status != "submitted":
            recommendation = application.recommendation
            assert recommendation.decision == "refer_to_human"
            assert recommendation.source == "system_fallback"
            assert recommendation.failure_code == "demo_example"
    failed = {
        name: [rule.rule_code for rule in application.evaluations[-1].rule_results
               if rule.result == "fail"]
        for name, application in found.items() if application.status != "submitted"
    }  # fmt: skip
    assert failed == {
        "Contoh Tunggakan Berjalan": ["R5"],
        "Contoh Riwayat Kuat Dua": [],
        "Contoh Cicilan Tinggi Satu": ["R3"],
        "Contoh Batas Skor Tepat": [],
    }


def test_the_example_for_the_ai_is_at_the_top_of_the_console(agent: Harness) -> None:
    reset_demo_if_due(agent.sessions, FIXED_NOW)
    with agent.sessions() as session:
        rows = list_applications(session, status=None, limit=20, offset=0)
    assert [row.full_name for row in rows] == [example.full_name for example in reversed(EXAMPLES)]


def test_the_ai_reviews_only_the_waiting_example(agent: Harness) -> None:
    reset_demo_if_due(agent.sessions, FIXED_NOW)
    services = agent.services(ScriptedAi(*gather_facts(), submit("approve")))
    assert review_next_application(services)
    assert not review_next_application(services)


def test_the_credit_values_are_those_of_the_bureau() -> None:
    profiles = load_profiles()
    for example in EXAMPLES:
        profile = profiles[example.nik]
        assert profile.registered_name == example.full_name
        if example.credit is None:
            continue
        assert example.credit.credit_score == profile.report.score
        loans = profile.active_loans
        assert example.credit.existing_monthly_installments == sum(
            (Decimal(loan.monthly_installment_rp) for loan in loans), Decimal(0)
        )
        assert example.credit.current_days_overdue == max(
            (loan.current_days_overdue for loan in loans), default=0
        )


def test_examples_survive_a_stricter_policy(agent: Harness, policy_file: Path) -> None:
    text = policy_file.read_text(encoding="utf-8")
    policy_file.write_text(text.replace("max_amount: 50000000", "max_amount: 15000000"), "utf-8")
    assert reset_demo_if_due(agent.sessions, FIXED_NOW)
    with agent.sessions() as session:
        assert session.scalar(select(func.count()).select_from(Disbursement)) == 1
        [approved] = session.scalars(
            select(Application.id).where(Application.status == "approved")
        ).all()
        assert approval_needs_a_note(session, approved)


def test_the_worker_resets_before_it_serves_and_only_in_the_public_demo(
    agent: Harness, usage_store: UsageStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = agent.submit()
    monkeypatch.setattr(worker, "get_session_factory", lambda: agent.sessions)
    monkeypatch.setattr(worker, "_work", lambda *_: None)
    with worker.agent_workers():
        assert [application.id for application in applications(agent)] == [kept]
    monkeypatch.setattr(
        worker, "services_from_settings", lambda: agent.services(None, public_demo=True)
    )
    with worker.agent_workers():
        assert len(applications(agent)) == len(EXAMPLES)


def test_a_running_worker_resets_at_midnight(
    agent: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [MIDNIGHT - timedelta(seconds=5)]
    monkeypatch.setattr(worker, "get_now", lambda: clock[0])
    monkeypatch.setattr(worker, "POLL_SECONDS", 0.05)
    services = agent.services(None, public_demo=True)
    stopping = threading.Event()
    thread = threading.Thread(target=worker._work, args=(services, stopping))
    thread.start()
    try:
        assert _wait_for_day(agent, clock[0])
        clock[0] = MIDNIGHT
        assert _wait_for_day(agent, clock[0])
    finally:
        stopping.set()
        thread.join(10)
    assert len(applications(agent)) == len(EXAMPLES)


def _wait_for_day(agent: Harness, now: datetime) -> bool:
    day = (now + timedelta(hours=7)).date()
    for _ in range(200):
        with agent.sessions() as session:
            if session.get(DemoReset, day):
                return True
        threading.Event().wait(0.05)
    return False
