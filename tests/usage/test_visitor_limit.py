"""Each visitor may submit a few applications a day (specs/007, FR-006 and FR-009)."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.clock import get_now
from app.db.models import Application
from app.main import app
from app.settings import get_settings
from tests.api.test_submit_application import APPLICATION_BODY
from tests.conftest import FIXED_NOW, UsageStore
from tests.web.conftest import HTMX, Browser, message

FORM = {**APPLICATION_BODY, "tenor_months": str(APPLICATION_BODY["tenor_months"])}
REFUSAL = (
    "Batas 2 pengajuan per hari untuk satu pengunjung sudah tercapai. Anda dapat mengirim "
    "pengajuan lagi besok mulai pukul 00.00 WIB. Status pengajuan dan konsol petugas tetap dapat "
    "dibuka."
)


def stored(session: Session) -> int:
    count = session.scalar(select(func.count()).select_from(Application))
    session.rollback()
    return count


def come_from(address: str) -> dict[str, dict[str, str]]:
    return {"headers": {"X-Forwarded-For": address}}


@pytest.fixture
def limited(usage_store: UsageStore) -> UsageStore:
    usage_store.configure(VISITOR_DAILY_LIMIT=2, TRUSTED_PROXIES=1)
    return usage_store


def test_the_form_refuses_the_next_application_politely(
    limited: UsageStore, visitor: Browser, db_session: Session
) -> None:
    for _ in range(2):
        assert visitor.post("/ajukan", FORM).status_code == 303
    refused = visitor.post("/ajukan", FORM)
    assert refused.status_code == 429
    assert message(refused) == ("error", REFUSAL)
    assert FORM["purpose"] in refused.text  # Nothing that was typed is lost.
    assert stored(db_session) == 2


def test_htmx_gets_the_same_refusal(limited: UsageStore, visitor: Browser) -> None:
    limited.configure(VISITOR_DAILY_LIMIT=0)
    assert visitor.post("/ajukan", FORM, headers=HTMX).status_code == 429


def test_the_json_api_has_the_same_limit(
    limited: UsageStore, visitor: Browser, db_session: Session
) -> None:
    client = visitor.client
    assert client.post("/applications", json=APPLICATION_BODY).status_code == 201
    assert visitor.post("/ajukan", FORM).status_code == 303
    refused = client.post("/applications", json=APPLICATION_BODY)
    assert refused.status_code == 429
    [error] = refused.json()["errors"]
    assert (error["field"], error["code"]) == (None, "visitor_limit")
    assert "2 applications" in error["message"]
    assert stored(db_session) == 2


def test_every_visitor_has_a_limit_of_their_own(limited: UsageStore, visitor: Browser) -> None:
    limited.configure(VISITOR_DAILY_LIMIT=1)
    first, second = come_from("198.51.100.7"), come_from("198.51.100.8")
    assert visitor.post("/ajukan", FORM, **first).status_code == 303
    assert visitor.post("/ajukan", FORM, **first).status_code == 429
    assert visitor.post("/ajukan", FORM, **second).status_code == 303
    # A made-up entry on the left changes nothing.
    forged = come_from("203.0.113.66, 198.51.100.7")
    assert visitor.post("/ajukan", FORM, **forged).status_code == 429


def test_a_new_day_starts_at_midnight_in_western_indonesia(
    limited: UsageStore, visitor: Browser
) -> None:
    limited.configure(VISITOR_DAILY_LIMIT=1)
    midnight = FIXED_NOW.replace(hour=17, minute=0)  # 00:00 WIB of 30 November.
    app.dependency_overrides[get_now] = lambda: midnight - timedelta(seconds=1)
    assert visitor.post("/ajukan", FORM).status_code == 303
    assert visitor.post("/ajukan", FORM).status_code == 429
    app.dependency_overrides[get_now] = lambda: midnight
    assert visitor.post("/ajukan", FORM).status_code == 303
    days = [key.split(":")[1] for key in limited.counter_keys()]
    assert days == ["2026-11-29", "2026-11-30"]


@pytest.mark.parametrize(
    "mistake",
    [{"nik": "123"}, {"birth_date": "2026-11-30"}],
    ids=["refused before storing", "refused by the service"],
)
def test_a_form_with_a_mistake_does_not_count(
    limited: UsageStore, visitor: Browser, db_session: Session, mistake: dict[str, str]
) -> None:
    for _ in range(3):
        assert visitor.post("/ajukan", {**FORM, **mistake}).status_code == 422
        assert visitor.client.post("/applications", json={**APPLICATION_BODY, **mistake}).is_error
    for _ in range(2):
        assert visitor.post("/ajukan", FORM).status_code == 303
    assert stored(db_session) == 2


def test_refused_tries_do_not_count_when_the_limit_is_raised(
    limited: UsageStore, visitor: Browser
) -> None:
    for _ in range(6):
        visitor.post("/ajukan", FORM)
    limited.configure(VISITOR_DAILY_LIMIT=3)
    assert visitor.post("/ajukan", FORM).status_code == 303
    assert visitor.post("/ajukan", FORM).status_code == 429


def test_the_counter_disappears_and_holds_no_address(limited: UsageStore, visitor: Browser) -> None:
    visitor.post("/ajukan", FORM, **come_from("198.51.100.7"))
    [key] = limited.counter_keys()
    assert key.startswith("visitor:2026-11-29:")
    assert "198.51.100.7" not in key
    assert 0 < limited.redis.ttl(limited.prefix + key) <= 2 * 24 * 60 * 60


def test_without_redis_submissions_go_on(
    limited: UsageStore, visitor: Browser, caplog: pytest.LogCaptureFixture
) -> None:
    limited.configure(REDIS_URL="redis://127.0.0.1:1/0", VISITOR_DAILY_LIMIT=1)
    for _ in range(2):
        assert visitor.post("/ajukan", FORM).status_code == 303
    assert "A submission was not counted" in caplog.text


def test_nothing_is_limited_when_redis_is_not_configured(
    visitor: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VISITOR_DAILY_LIMIT", "0")
    get_settings.cache_clear()
    assert visitor.post("/ajukan", FORM).status_code == 303


def test_the_limit_is_described_in_the_api_document(anonymous_client: TestClient) -> None:
    paths = anonymous_client.get("/openapi.json").json()["paths"]
    assert "429" in paths["/applications"]["post"]["responses"]
