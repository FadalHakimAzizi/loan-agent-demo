"""Who is signed in to the console: a signed cookie that ends with the browser session (FR-012).

The cookie is signed but readable, so it never holds the officer's key. Its tag is computed from the
key, so a changed key ends every session that was started with the old one.
"""

import hashlib
import hmac
import secrets
from dataclasses import asdict, dataclass
from typing import Annotated

from fastapi import Depends, Form, Request, Response
from itsdangerous import BadSignature, URLSafeSerializer

from app.settings import get_settings
from app.web.pages import FormRefused, SignInRequired

_COOKIE = "konsol"
_PATH = "/konsol"


@dataclass(frozen=True)
class ConsoleSession:
    officer: str
    tag: str
    # Every form sends it back, so a form on another site cannot act for a signed-in officer.
    # It also stops an old page from acting as the officer who signed in later.
    token: str


def start_session(request: Request, response: Response, officer: str) -> None:
    session = ConsoleSession(officer, _tag(officer), secrets.token_urlsafe(16))
    response.set_cookie(
        _COOKIE,
        _serializer().dumps(asdict(session)),
        path=_PATH,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
    )


def end_session(response: Response) -> None:
    response.delete_cookie(_COOKIE, path=_PATH)


def console_session(request: Request) -> ConsoleSession:
    try:
        session = ConsoleSession(**_serializer().loads(request.cookies.get(_COOKIE, "")))
    except BadSignature:
        raise SignInRequired from None
    if session.officer not in get_settings().officer_keys or not hmac.compare_digest(
        session.tag, _tag(session.officer)
    ):
        raise SignInRequired
    return session


CurrentSession = Annotated[ConsoleSession, Depends(console_session)]


def session_of_form(session: CurrentSession, token: Annotated[str, Form()] = "") -> ConsoleSession:
    if not hmac.compare_digest(token.encode(), session.token.encode()):
        raise FormRefused
    return session


# For every request that changes something.
FormSession = Annotated[ConsoleSession, Depends(session_of_form)]


def _serializer() -> URLSafeSerializer:
    return URLSafeSerializer(get_settings().session_secret.get_secret_value(), salt="console")


def _tag(officer: str) -> str:
    settings = get_settings()
    key = settings.officer_keys[officer].get_secret_value()
    secret = settings.session_secret.get_secret_value()
    return hmac.new(secret.encode(), key.encode(), hashlib.sha256).hexdigest()
