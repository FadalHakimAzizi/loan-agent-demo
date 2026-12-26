"""Shared test fixtures.

Unit tests in tests/unit use none of these and need no database. API tests ask for `client` or
`db_session`, which run against TEST_DATABASE_URL after `alembic upgrade head`, and empty the
tables after every test. The clock is fixed at FIXED_NOW so ages and dates never drift.
"""

import json
import logging
import shutil
import socket
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.clock import get_now
from app.db.session import get_session
from app.main import app
from app.settings import get_settings
from evals.pii_scan import Finding, scan_text, scan_traces

FIXED_NOW = datetime(2026, 11, 29, 3, 0, tzinfo=UTC)
TABLES = (
    "demo_resets",
    "recommendations",
    "trace_steps",
    "agent_runs",
    "disbursements",
    "decisions",
    "status_changes",
    "rule_results",
    "evaluations",
    "applications",
)
OFFICER_KEYS = {
    "officer-a": "test-only-key-for-officer-a",
    "officer-b": "test-only-key-for-officer-b",
}


def _fail_on(findings: list[Finding]) -> None:
    if findings:
        lines = "\n".join(map(str, findings))
        pytest.fail(f"The scan found unmasked identifiers:\n{lines}", pytrace=False)


@pytest.fixture(scope="session", autouse=True)
def no_ai_service_and_no_workers() -> Iterator[None]:
    """Tests never use a real AI service key, and only a test that asks for a worker gets one."""
    with pytest.MonkeyPatch.context() as environment:
        environment.setenv("GROQ_API_KEY", "")
        environment.setenv("AGENT_MAX_RUNS", "0")
        environment.setenv("BUREAU_URL", "")
        environment.setenv("REDIS_URL", "")
        environment.setenv("PUBLIC_DEMO", "false")
        environment.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")
        get_settings.cache_clear()
        yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def ai_service_calls(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Fail every regular test that tries to reach the AI service (spec 005, FR-009).

    The application turns a connection error into "refer to human", so an error alone could go
    unnoticed. The list holds the host names that were looked up.
    """
    calls: list[str] = []
    look_up = socket.getaddrinfo

    def refuse(host: str | bytes | None, *args: object, **kwargs: object) -> object:
        name = host.decode() if isinstance(host, bytes) else str(host)
        if name == "groq.com" or name.endswith(".groq.com"):
            calls.append(name)
            raise socket.gaierror("Regular tests must not call the AI service.")
        return look_up(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    yield calls
    if calls:
        pytest.fail(f"The test tried to reach the AI service: {calls}", pytrace=False)


@pytest.fixture(scope="session", autouse=True)
def audit_formatted_logs() -> Iterator[None]:
    """Scan the logging output emitted throughout the suite, including fixture teardown."""
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    root = logging.getLogger()
    root.addHandler(handler)
    try:
        yield
        _fail_on(scan_text("test logs", stream.getvalue()))
    finally:
        root.removeHandler(handler)
        handler.close()
        stream.close()


@pytest.fixture(scope="session")
def db_engine() -> Iterator[Engine]:
    url = get_settings().test_database_url
    if not url:
        pytest.fail("TEST_DATABASE_URL is not set; copy .env.example to .env (see quickstart.md)")
    engine = create_engine(url)
    config = Config("alembic.ini")
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Iterator[Session]:
    session = sessionmaker(db_engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        with Session(db_engine) as reader:
            findings = scan_traces(reader)
        with db_engine.begin() as connection:
            connection.execute(text(f"TRUNCATE {', '.join(TABLES)} CASCADE"))
        _fail_on(findings)


@dataclass
class UsageStore:
    """The daily counters of one test. A random prefix keeps tests that run together apart."""

    redis: Redis
    prefix: str
    environment: pytest.MonkeyPatch

    def configure(self, **settings: object) -> None:
        """Change settings, for example VISITOR_DAILY_LIMIT=1."""
        for name, value in settings.items():
            self.environment.setenv(name, str(value))
        get_settings.cache_clear()

    def counter_keys(self) -> list[str]:
        return sorted(key.removeprefix(self.prefix) for key in self.redis.keys(f"{self.prefix}*"))


@pytest.fixture
def usage_store(monkeypatch: pytest.MonkeyPatch) -> Iterator[UsageStore]:
    """Turn the counters on. This needs the Redis of docker-compose.yml."""
    url = get_settings().test_redis_url
    redis = Redis.from_url(url, decode_responses=True)
    redis.ping()
    store = UsageStore(redis, f"test-{uuid4().hex}:", monkeypatch)
    store.configure(REDIS_URL=url, REDIS_KEY_PREFIX=store.prefix)
    yield store
    if keys := redis.keys(f"{store.prefix}*"):
        redis.delete(*keys)
    redis.close()
    get_settings.cache_clear()


@pytest.fixture
def fixed_now() -> datetime:
    return FIXED_NOW


def officer_headers(officer_id: str) -> dict[str, str]:
    return {"X-Officer-Id": officer_id, "X-Officer-Key": OFFICER_KEYS[officer_id]}


@pytest.fixture
def officers(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Configure the two demo officers of OFFICER_KEYS."""
    monkeypatch.setenv("OFFICER_KEYS", json.dumps(OFFICER_KEYS))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def anonymous_client(db_session: Session, officers: None) -> Iterator[TestClient]:
    """A client without officer headers, like an applicant's."""
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_now] = lambda: FIXED_NOW
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def client(anonymous_client: TestClient) -> TestClient:
    """A client that acts as officer-a unless a request passes other officer headers."""
    anonymous_client.headers.update(officer_headers("officer-a"))
    return anonymous_client


@pytest.fixture
def policy_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A private copy of config/policy.yaml that the application reads instead of the real one."""
    path = tmp_path / "policy.yaml"
    shutil.copy(Path("config/policy.yaml"), path)
    monkeypatch.setenv("POLICY_PATH", str(path))
    get_settings.cache_clear()
    yield path
    get_settings.cache_clear()
