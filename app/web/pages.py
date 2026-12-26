"""Rendering for all pages, with the security headers and the pages for errors.

Every page is rendered in full. HTMX requests take the part they need out of it (hx-select).
"""

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import RedirectResponse
from fastapi.routing import APIRoute
from fastapi.templating import Jinja2Templates
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from starlette.exceptions import HTTPException

from app.applications import ApplicationNotFound
from app.domain.policy import PolicyError
from app.settings import DEMO_OFFICERS, get_settings
from app.web import display

logger = logging.getLogger(__name__)

STATIC_FOLDER = Path(__file__).parent / "static"
SIGN_IN = "/konsol/masuk"
SECURITY_HEADERS = {
    # No inline script or style, and nothing from another host. If applicant text ever got into a
    # page as markup, the browser would still not run it (FR-014).
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
        "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}

_environment = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=True,
    undefined=StrictUndefined,  # A misspelled name is an error and not an empty text.
    trim_blocks=True,
    lstrip_blocks=True,
)
_environment.globals["show"] = display
_environment.globals["demo_officers"] = DEMO_OFFICERS
_templates = Jinja2Templates(env=_environment)


class SignInRequired(Exception):
    """The page needs an officer, and this request has no valid session."""


class FormRefused(Exception):
    """The form does not carry the token of this session."""


def render(request: Request, template: str, status_code: int = 200, **context: Any) -> Response:
    context["public_demo"] = get_settings().public_demo
    return _templates.TemplateResponse(
        request=request, name=template, context=context, status_code=status_code
    )


def is_htmx(request: Request) -> bool:
    return request.headers.get("HX-Request") == "true"


def go_to(request: Request, address: str) -> Response:
    """Open another page. HTMX would follow a normal redirect and put that page into this one."""
    if is_htmx(request):
        return Response(status_code=204, headers={"HX-Redirect": address})
    return RedirectResponse(address, status_code=303)


class PageRoute(APIRoute):
    """Answers errors with a page, where the JSON API answers them with JSON."""

    def get_route_handler(self) -> Callable:
        handle = super().get_route_handler()

        async def handle_page(request: Request) -> Response:
            try:
                response = await handle(request)
            except SignInRequired:
                response = go_to(request, SIGN_IN)
            except Exception as exc:
                response = _error_page(request, exc)
            response.headers.update(SECURITY_HEADERS)
            return response

        return handle_page


def _error_page(request: Request, exc: Exception) -> Response:
    match exc:
        case ApplicationNotFound():
            status, title = 404, "Halaman tidak ditemukan"
            text = "Tidak ada pengajuan dengan referensi ini. Periksa kembali tautannya."
            if get_settings().public_demo:
                text += (
                    " Data demo dihapus setiap hari pukul 00.00 WIB, jadi pengajuan dari hari "
                    "sebelumnya sudah tidak ada."
                )
        case FormRefused():
            status, title = 403, "Formulir tidak berlaku lagi"
            text = "Tidak ada yang diubah. Buka kembali halamannya, lalu coba lagi."
        case RequestValidationError() | HTTPException():  # The latter: a broken request body.
            status, title = 422, "Permintaan tidak dapat dibaca"
            text = "Tidak ada yang diubah. Buka kembali halamannya, lalu coba lagi."
        case PolicyError():
            logger.error("Application evaluation blocked: %s", exc)
            status, title = 503, "Pengajuan belum dapat diproses"
            text = "Pengajuan Anda belum tersimpan. Silakan coba lagi nanti."
        case _:
            logger.error("A page failed.", exc_info=exc)
            status, title = 500, "Terjadi kesalahan pada sistem"
            text = "Silakan coba lagi nanti."
    response = render(request, "error.html", status, title=title, text=text)
    # The page has none of the parts that an HTMX request asks for, so it replaces the whole main.
    response.headers.update(
        {"HX-Retarget": "main", "HX-Reselect": "main", "HX-Reswap": "outerHTML"}
    )
    return response
