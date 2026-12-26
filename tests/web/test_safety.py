"""Spec 006, FR-013 and FR-014: no unmasked identifiers, and applicant text stays text."""

import re
from html.parser import HTMLParser
from uuid import UUID

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.web import console, display
from evals.pii_scan import scan_text
from tests.agent.conftest import Harness
from tests.agent.fakes import POSSIBLE_INJECTION, ScriptedAi, call, gather_facts, submit
from tests.api import helpers
from tests.web.conftest import HTMX, Browser, message

MARKUP = {
    "script": "<script>alert(1)</script>",
    "attribute": '"><img src=x onerror=alert(1)>',
    "closing tags": "</textarea></details><h1>Judul palsu</h1>",
    "htmx": "' hx-get='/konsol/keluar' hx-trigger='load",
    "template": "{{ console.token }} {# a #} {{ 7 * 7 }}",
}
RANDOM_VALUES = re.compile(r"[0-9a-f]{32}|name=\"token\" value=\"[^\"]*\"")


def reviewed(agent: Harness, text: str) -> UUID:
    """An application with the text in every place that an applicant or the AI can write to."""
    ai = ScriptedAi(
        call("verify_identity", reasoning=text),
        *gather_facts(),
        submit("approve", text),
        injection=POSSIBLE_INJECTION,
    )
    application = {"full_name": f"Budi {text}"[:100], "purpose": text}
    return agent.review(ai, application=application).id


def all_pages(browser: Browser, application_id: UUID) -> dict[str, str]:
    addresses = [
        "/ajukan",
        f"/ajukan/diterima/{application_id}",
        f"/status/{application_id}",
        "/konsol/masuk",
        "/konsol",
        f"/konsol/pengajuan/{application_id}",
    ]
    return {address: browser.get(address).text for address in addresses}


class Markup(HTMLParser):
    """The tags of a page with their attributes, and all text between them."""

    def __init__(self, body: str) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.text = ""
        self.feed(body)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data: str) -> None:
        self.text += data


@pytest.mark.parametrize("text", MARKUP.values(), ids=MARKUP)
def test_markup_is_shown_as_text(officer: Browser, agent: Harness, text: str):
    application_id = reviewed(agent, text)
    page = officer.open(application_id)
    done = officer.press(page, application_id, "keputusan", decision="reject", note=text)
    assert message(done)[0] == "success"

    for address, body in all_pages(officer, application_id).items():
        page = Markup(body)
        assert not {tag for tag, _ in page.tags} & {"img", "iframe", "object", "style"}
        assert [tag for tag, _ in page.tags].count("h1") == 1
        attributes = {name for _, attrs in page.tags for name in attrs}
        assert not {name for name in attributes if name.startswith("on") or name == "hx-get"}
        assert all(attrs.get("src") for tag, attrs in page.tags if tag == "script")
        if address.startswith("/konsol/pengajuan/"):
            # The name, purpose, note (twice), reason, and reasoning show the text as it was typed.
            assert page.text.count(text) >= 6


def test_no_page_shows_a_full_identifier(officer: Browser, agent: Harness, db_session: Session):
    text = "NIK 0098765432109876, telepon 0812-3456-7890 atau +62 812 3456 7891"
    application_id = reviewed(agent, text)
    page = officer.open(application_id)
    officer.press(page, application_id, "keputusan", decision="approve", note=text)
    for address, body in all_pages(officer, application_id).items():
        assert scan_text(address, RANDOM_VALUES.sub("<random>", body)) == []
    shown = officer.open(application_id).text
    assert shown.count("************9876") >= 4  # name, purpose, note, and trace


@pytest.mark.parametrize("status", display.STATUSES)
def test_every_page_has_the_security_headers(officer: Browser, db_session: Session, status: str):
    application_id = helpers.in_status(db_session, status)
    answers = [
        officer.get(address)
        for address in (
            "/",
            "/ajukan",
            f"/status/{application_id}",
            "/status/tidak-ada",
            "/konsol/masuk",
            "/konsol",
            f"/konsol/pengajuan/{application_id}",
        )
    ]
    answers.append(officer.post("/konsol/keluar", {"token": "wrong"}))
    for answer in answers:
        policy = answer.headers["Content-Security-Policy"]
        assert "default-src 'none'" in policy and "script-src 'self';" in policy
        assert "unsafe" not in policy
        assert answer.headers["X-Content-Type-Options"] == "nosniff"
        assert answer.headers["Cache-Control"] == "no-store"
        # The policy would block inline code, so no page may need it.
        assert not re.search(r"<script(?![^>]*\ssrc=)|<style| style=|\son\w+=", answer.text)


def test_an_error_page_replaces_the_whole_page_for_htmx(officer: Browser):
    response = officer.get("/konsol/pengajuan/tidak-ada", headers=HTMX)
    assert response.status_code == 404
    assert (response.headers["HX-Retarget"], response.headers["HX-Reselect"]) == ("main", "main")


def test_a_broken_request_body_gives_a_page(visitor: Browser):
    headers = {"Content-Type": "multipart/form-data; boundary=x"}
    response = visitor.client.post("/ajukan", content=b"broken", headers=headers)
    assert response.status_code == 422
    assert "Permintaan tidak dapat dibaca" in response.text


def test_an_unexpected_error_gives_a_page_without_details(
    officer: Browser, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    def fail(*_args: object) -> None:
        raise RuntimeError("internal detail")

    monkeypatch.setattr(console, "count_by_status", fail)
    response = officer.get("/konsol")
    assert response.status_code == 500
    assert "Terjadi kesalahan pada sistem" in response.text
    assert "internal detail" not in response.text
    assert "internal detail" in caplog.text


def test_the_static_files_are_served(visitor: Browser):
    page = visitor.get("/ajukan").text
    files = set(re.findall(r'"(/static/[^"]+)"', page))
    assert len(files) == 4
    for address in files:
        assert visitor.get(address).status_code == 200


def test_the_json_api_is_unchanged(visitor: Browser, db_session: Session, db_engine: Engine):
    application_id = helpers.pending(db_session)
    response = visitor.get(f"/applications/{application_id}")
    assert response.status_code == 401
    assert response.json()["errors"][0]["code"] == "officer_not_recognized"
    assert not [path for path in visitor.get("/openapi.json").json()["paths"] if "konsol" in path]
    assert sessionmaker(db_engine)  # The engine fixture migrates the database.
