"""Spec 006, user story 5: only a signed-in officer sees the console."""

import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from itsdangerous import URLSafeSerializer
from sqlalchemy.orm import Session

from app.settings import get_settings
from tests.api import helpers
from tests.conftest import OFFICER_KEYS
from tests.web.conftest import HTMX, Browser, hidden, visible_text

ACTIONS = ("keputusan", "pencairan")


def assert_sign_in_needed(response) -> None:
    assert (response.status_code, response.headers["location"]) == (303, "/konsol/masuk")
    assert response.text == ""


def read_without_the_secret(cookie: str) -> dict[str, str]:
    _, content = URLSafeSerializer("another secret").loads_unsafe(cookie)
    return content


def test_console_pages_need_a_sign_in(visitor: Browser, db_session: Session):
    application_id = helpers.pending(db_session)
    for address in ("/konsol", "/konsol?status=approved", f"/konsol/pengajuan/{application_id}"):
        assert_sign_in_needed(visitor.get(address))
    # Without a session, nobody learns whether an application exists.
    assert_sign_in_needed(visitor.get(f"/konsol/pengajuan/{uuid4()}"))
    assert_sign_in_needed(visitor.get("/konsol/pengajuan/bukan-uuid"))


def test_console_actions_need_a_sign_in(visitor: Browser, db_session: Session):
    application_id = helpers.pending(db_session)
    before = helpers.snapshot(db_session, application_id)
    data = {"decision": "approve", "idempotency_key": "kunci", "token": "x"}
    for action in ACTIONS:
        assert_sign_in_needed(visitor.post(f"/konsol/pengajuan/{application_id}/{action}", data))
    assert_sign_in_needed(visitor.post("/konsol/keluar", {}))
    assert helpers.snapshot(db_session, application_id) == before


def test_an_htmx_request_without_a_session_opens_the_sign_in_page(visitor: Browser):
    response = visitor.get("/konsol", headers=HTMX)
    assert response.status_code == 204
    assert response.headers["HX-Redirect"] == "/konsol/masuk"


@pytest.mark.parametrize(
    ("officer", "key"),
    [
        pytest.param("officer-a", "wrong-key-for-officer-a", id="wrong key"),
        pytest.param("officer-a", OFFICER_KEYS["officer-b"], id="key of the other officer"),
        pytest.param("officer-x", OFFICER_KEYS["officer-a"], id="unknown officer"),
        pytest.param("", "", id="nothing filled in"),
        pytest.param("officer-a", "kunci-é", id="not ASCII"),
    ],
)
def test_a_wrong_sign_in_gives_one_message(visitor: Browser, officer: str, key: str):
    response = visitor.post("/konsol/masuk", {"officer": officer, "key": key})
    assert response.status_code == 401
    assert "Identitas petugas atau kunci salah." in visible_text(response)
    assert "set-cookie" not in response.headers
    assert_sign_in_needed(visitor.get("/konsol"))


def test_the_cookie_ends_with_the_browser_and_does_not_hold_the_key(visitor: Browser):
    visitor.sign_in("officer-a")
    response = visitor.post(
        "/konsol/masuk", {"officer": "officer-a", "key": OFFICER_KEYS["officer-a"]}
    )
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/konsol" in cookie
    assert "Max-Age" not in cookie and "expires" not in cookie.lower()
    assert "Secure" not in cookie  # http on a laptop

    content = read_without_the_secret(cookie.split("=", 1)[1].split(";")[0])
    assert content["officer"] == "officer-a"
    assert OFFICER_KEYS["officer-a"] not in json.dumps(content)


def test_the_cookie_is_secure_over_https(visitor: Browser):
    https = TestClient(visitor.client.app, base_url="https://testserver", follow_redirects=False)
    response = https.post(
        "/konsol/masuk", data={"officer": "officer-a", "key": OFFICER_KEYS["officer-a"]}
    )
    assert "Secure" in response.headers["set-cookie"]


def test_sign_out_forgets_the_officer(officer: Browser):
    page = officer.get("/konsol")
    assert "Masuk sebagai officer-a" in visible_text(page)
    response = officer.post("/konsol/keluar", {"token": hidden(page, "token")})
    assert_sign_in_needed(response)
    assert_sign_in_needed(officer.get("/konsol"))


@pytest.mark.parametrize(
    "keys",
    [
        pytest.param({**OFFICER_KEYS, "officer-a": "a-new-key-for-officer-a"}, id="changed"),
        pytest.param({"officer-b": OFFICER_KEYS["officer-b"]}, id="removed"),
    ],
)
def test_a_changed_or_removed_key_ends_the_session(
    officer: Browser, monkeypatch: pytest.MonkeyPatch, keys: dict[str, str]
):
    assert officer.get("/konsol").status_code == 200
    monkeypatch.setenv("OFFICER_KEYS", json.dumps(keys))
    get_settings.cache_clear()
    assert_sign_in_needed(officer.get("/konsol"))


def test_a_changed_cookie_is_refused(officer: Browser):
    content = read_without_the_secret(officer.client.cookies["konsol"])
    forged = URLSafeSerializer("a guessed secret", salt="console").dumps(content)
    for cookie in (forged, "abc", ""):
        officer.client.cookies.clear()
        assert_sign_in_needed(officer.get("/konsol", headers={"Cookie": f"konsol={cookie}"}))


@pytest.mark.parametrize("token", ["", "wrong", "é"])
def test_a_form_without_the_token_of_the_session_changes_nothing(
    officer: Browser, db_session: Session, token: str
):
    application_id = helpers.pending(db_session)
    before = helpers.snapshot(db_session, application_id)
    data = {"decision": "approve", "idempotency_key": "kunci", "token": token}
    for address in [f"/konsol/pengajuan/{application_id}/{action}" for action in ACTIONS]:
        response = officer.post(address, data)
        assert response.status_code == 403
        assert "Tidak ada yang diubah." in visible_text(response)
    assert officer.post("/konsol/keluar", {"token": token}).status_code == 403
    assert officer.get("/konsol").status_code == 200
    assert helpers.snapshot(db_session, application_id) == before


def test_an_old_page_cannot_act_as_the_officer_who_signed_in_later(
    officer: Browser, db_session: Session
):
    application_id = helpers.approved(db_session, "officer-a")
    officer.sign_in("officer-b")
    page_of_b = officer.open(application_id)
    officer.sign_in("officer-a")
    response = officer.press(page_of_b, application_id, "pencairan")
    assert response.status_code == 403
    assert helpers.snapshot(db_session, application_id)["status"] == "approved"
