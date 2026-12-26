"""The public demo: one-click officers and notices (specs/007, user story 1)."""

from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from tests.api import helpers
from tests.conftest import OFFICER_KEYS, UsageStore
from tests.web.conftest import Browser, message, visible_text

NOTICE = "Isi hanya data fiktif. Semua data demo dihapus setiap hari pukul 00.00 WIB."


def sign_in_with_one_click(browser: Browser, officer: str) -> None:
    response = browser.post("/konsol/masuk/demo", {"officer": officer})
    assert (response.status_code, response.headers["location"]) == (303, "/konsol")


def test_the_sign_in_page_offers_both_officers_and_no_key(
    visitor: Browser, public_demo: UsageStore
) -> None:
    page = visitor.get("/konsol/masuk")
    assert "Masuk sebagai Officer Demo A Masuk sebagai Officer Demo B" in visible_text(page)
    assert 'type="password"' not in page.text
    for key in OFFICER_KEYS.values():
        assert key not in page.text


def test_one_officer_approves_and_the_other_disburses(
    visitor: Browser, public_demo: UsageStore, db_session: Session
) -> None:
    application = helpers.pending(db_session)
    sign_in_with_one_click(visitor, "officer-a")
    visitor.press(visitor.open(application), application, "keputusan", decision="approve")
    page = visitor.open(application)
    assert "Ganti ke Officer Demo B" in visible_text(page)
    assert "Ganti ke Officer Demo A" not in visible_text(page)

    sign_in_with_one_click(visitor, "officer-b")
    paid = visitor.press(visitor.open(application), application, "pencairan")
    assert message(paid)[0] == "success"
    state = helpers.snapshot(db_session, application)
    assert state["decision"] == ("approved", "officer-a", None)
    assert state["status"] == "disbursed"


def test_the_approver_still_cannot_disburse(
    visitor: Browser, public_demo: UsageStore, db_session: Session
) -> None:
    application = helpers.approved(db_session, "officer-a")
    sign_in_with_one_click(visitor, "officer-b")
    page = visitor.open(application)
    key = page.text.split('name="idempotency_key" value="')[1].split('"')[0]
    sign_in_with_one_click(visitor, "officer-a")
    page = visitor.open(application)
    refused = visitor.press(page, application, "pencairan", idempotency_key=key)
    assert refused.status_code == 403
    assert helpers.snapshot(db_session, application)["status"] == "approved"


@pytest.mark.parametrize("officer", ["", "officer-c", "officer-a "])
def test_only_the_two_demo_officers_have_a_button(
    visitor: Browser, public_demo: UsageStore, officer: str
) -> None:
    assert visitor.post("/konsol/masuk/demo", {"officer": officer}).status_code == 422
    assert visitor.get("/konsol").status_code == 303


@pytest.mark.parametrize("officer", OFFICER_KEYS)
def test_outside_the_public_demo_one_click_does_not_sign_in(visitor: Browser, officer: str) -> None:
    assert visitor.post("/konsol/masuk/demo", {"officer": officer}).status_code == 403
    assert visitor.get("/konsol").status_code == 303
    page = visitor.get("/konsol/masuk")
    assert "Officer Demo" not in page.text
    assert 'type="password"' in page.text


def test_every_page_says_that_the_data_is_fictional_and_temporary(
    visitor: Browser, public_demo: UsageStore, db_session: Session
) -> None:
    application = helpers.pending(db_session)
    addresses = ["/ajukan", f"/ajukan/diterima/{application}", f"/status/{application}"]
    for address in [*addresses, "/konsol/masuk", "/status/bukan-uuid"]:
        assert NOTICE in visible_text(visitor.get(address)), address
    assert "masuk sebagai Officer Demo A dengan satu klik" in visible_text(visitor.get("/ajukan"))


def test_a_link_from_yesterday_explains_the_daily_reset(
    visitor: Browser, public_demo: UsageStore
) -> None:
    page = visitor.get(f"/status/{uuid4()}")
    assert page.status_code == 404
    assert "pengajuan dari hari sebelumnya sudah tidak ada" in visible_text(page)


def test_a_development_app_has_no_demo_notices(visitor: Browser) -> None:
    for address in ("/ajukan", "/konsol/masuk", f"/status/{uuid4()}"):
        page = visitor.get(address)
        assert "Demo publik" not in page.text
        assert "00.00 WIB" not in page.text
