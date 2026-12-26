import re
from collections.abc import Iterator
from html import unescape
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from app.settings import get_settings
from tests.agent.conftest import agent  # noqa: F401  (a fixture)
from tests.conftest import OFFICER_KEYS

HTMX = {"HX-Request": "true"}


def visible_text(response: httpx.Response) -> str:
    """What a reader sees, on one line. Markup in applicant text counts as text."""
    body = re.sub(r"<head>.*?</head>", " ", response.text, flags=re.DOTALL)
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", body)).split())


def hidden(response: httpx.Response, name: str) -> str:
    """The value of a hidden field. Every form of a page has the same one."""
    [value] = set(re.findall(rf'<input type="hidden" name="{name}" value="([^"]*)"', response.text))
    return value


def message(response: httpx.Response) -> tuple[str, str]:
    """The kind and the text of the one message about an action."""
    found = re.findall(
        r'<div class="message (\w+)" role="\w+"\s+tabindex="-1" autofocus>(.*?)</div>',
        response.text,
        flags=re.DOTALL,
    )
    [(kind, text)] = found
    return kind, " ".join(unescape(text).split())


class Browser:
    """A visitor with cookies who does not follow redirects, so a test can see them."""

    def __init__(self, client: TestClient) -> None:
        client.follow_redirects = False
        self.client = client

    def get(self, address: str, **kwargs) -> httpx.Response:
        return self.client.get(address, **kwargs)

    def post(self, address: str, data: dict[str, str], **kwargs) -> httpx.Response:
        return self.client.post(address, data=data, **kwargs)

    def sign_in(self, officer: str = "officer-a") -> None:
        response = self.post("/konsol/masuk", {"officer": officer, "key": OFFICER_KEYS[officer]})
        assert (response.status_code, response.headers["location"]) == (303, "/konsol")

    def open(self, application_id: UUID) -> httpx.Response:
        response = self.get(f"/konsol/pengajuan/{application_id}")
        assert response.status_code == 200
        return response

    def press(
        self, page: httpx.Response, application_id: UUID, action: str, **fields: str
    ) -> httpx.Response:
        """Send a form of a detail page that was opened earlier."""
        data = {"token": hidden(page, "token"), **fields}
        if action == "pencairan" and "idempotency_key" not in fields:
            data["idempotency_key"] = hidden(page, "idempotency_key")
        return self.post(f"/konsol/pengajuan/{application_id}/{action}", data)


@pytest.fixture
def visitor(monkeypatch: pytest.MonkeyPatch, anonymous_client: TestClient) -> Iterator[Browser]:
    # A fixed secret, so a session survives a test that reads the settings again.
    monkeypatch.setenv("SESSION_SECRET", "test-only-session-secret-0123456789")
    get_settings.cache_clear()
    yield Browser(anonymous_client)
    get_settings.cache_clear()


@pytest.fixture
def officer(visitor: Browser) -> Browser:
    """A browser in which officer-a is signed in."""
    visitor.sign_in("officer-a")
    return visitor
