"""The background workers inside the running application."""

import threading
import time
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.agent import worker
from app.db.session import get_session
from app.main import app
from app.settings import get_settings
from tests.agent.conftest import Harness
from tests.agent.fakes import ScriptedAi, gather_facts, submit
from tests.api.test_submit_application import APPLICATION_BODY


def wait_for(condition: Callable[[], bool], seconds: float = 15) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "The condition did not become true in time."
        time.sleep(0.05)


def worker_threads() -> list[str]:
    return [thread.name for thread in threading.enumerate() if thread.name.startswith("agent-")]


@pytest.fixture
def with_workers(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    def configure(services: worker.AgentServices) -> None:
        monkeypatch.setattr(worker, "services_from_settings", lambda: services)
        monkeypatch.setattr(worker, "POLL_SECONDS", 0.05)

    return configure


def test_a_submission_over_http_is_reviewed_without_another_request(
    agent: Harness, client: TestClient, with_workers: Callable[..., None]
) -> None:
    release = threading.Event()

    async def after_the_response() -> object:
        assert release.wait(timeout=10)
        return submit("approve")

    def own_session() -> Iterator[Session]:
        # As in the real application: a shared session would keep showing the status it read first.
        with agent.sessions() as session:
            yield session

    app.dependency_overrides[get_session] = own_session
    with_workers(agent.services(ScriptedAi(*gather_facts(), after_the_response)))
    with TestClient(app, headers=dict(client.headers)) as running:
        assert len(worker_threads()) == 2
        response = running.post("/applications", json=APPLICATION_BODY)
        assert response.status_code == 201
        assert response.json()["status"] == "submitted"

        path = f"/applications/{response.json()['id']}"
        wait_for(lambda: running.get(path).json()["status"] == "in_review")
        release.set()
        wait_for(lambda: running.get(path).json()["status"] == "pending_approval")
        assert running.get(path).json()["recommendation"]["decision"] == "approve"
    wait_for(lambda: not worker_threads())


def test_a_worker_survives_an_error(
    agent: Harness, with_workers: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    services = agent.services(ScriptedAi(submit("refer_to_human")), agent_max_runs=1)
    real, failures = worker.review_next_application, []

    def fail_once(given: worker.AgentServices) -> bool:
        if not failures:
            failures.append(1)
            raise OperationalError("SELECT 1", {}, Exception("the database is away"))
        return real(given)

    monkeypatch.setattr(worker, "review_next_application", fail_once)
    with_workers(services)
    application_id = agent.submit()
    with worker.agent_workers():
        wait_for(lambda: agent.load(application_id).status == "pending_approval")
    assert failures
    wait_for(lambda: not worker_threads())


def test_no_worker_starts_when_no_run_is_allowed() -> None:
    assert get_settings().agent_max_runs == 0
    with worker.agent_workers():
        assert worker_threads() == []


def test_a_key_decides_whether_the_ai_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    assert worker.services_from_settings().open_ai is None
    monkeypatch.setenv("GROQ_API_KEY", "not-a-real-key")
    get_settings.cache_clear()
    try:
        assert worker.services_from_settings().open_ai is worker.open_groq
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
