"""The officer console: sign in, list, detail page, and the officer actions of feature 004.

The console has no rules of its own. It calls the same functions as the JSON API and shows what they
answer.
"""

from collections.abc import Callable
from datetime import datetime
from itertools import groupby
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Form, Request, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.dependencies import ApplicationId
from app.api.officers import is_officer
from app.api.schemas import ApplicationOut, DecisionCreate
from app.applications import get_application
from app.clock import get_now
from app.db.repository import count_by_status, list_applications, load_final_check
from app.db.session import get_session
from app.domain.masking import mask_text
from app.domain.status import OFFICER_ACTIONS, InvalidTransition
from app.officer_actions import (
    ActionRefused,
    OfficerDecision,
    approval_needs_a_note,
    decide_application,
    disburse_application,
)
from app.settings import get_settings
from app.web import display
from app.web.messages import NOTE_TOO_LONG, WRONG_SIGN_IN, Message, refusal
from app.web.pages import SIGN_IN, FormRefused, PageRoute, go_to, render
from app.web.sessions import (
    ConsoleSession,
    CurrentSession,
    FormSession,
    end_session,
    start_session,
)

router = APIRouter(prefix="/konsol", route_class=PageRoute, include_in_schema=False)

PAGE_SIZE = 20

DatabaseSession = Annotated[Session, Depends(get_session)]
Now = Annotated[datetime, Depends(get_now)]


@router.get("/masuk")
def show_sign_in(request: Request) -> Response:
    return render(request, "sign_in.html", error=None)


@router.post("/masuk")
def sign_in(
    request: Request, officer: Annotated[str, Form()] = "", key: Annotated[str, Form()] = ""
) -> Response:
    if not is_officer(officer, key):
        # One message for an unknown officer and for a wrong key.
        return render(request, "sign_in.html", 401, error=WRONG_SIGN_IN)
    return _open_console(request, officer)


@router.post("/masuk/demo")
def sign_in_as_demo_officer(
    request: Request, officer: Annotated[Literal["officer-a", "officer-b"], Form()]
) -> Response:
    """One click instead of a key, only in the public demo (spec 007, FR-012)."""
    if not get_settings().public_demo:
        raise FormRefused
    return _open_console(request, officer)


def _open_console(request: Request, officer: str) -> Response:
    response = go_to(request, "/konsol")
    start_session(request, response, officer)
    return response


@router.post("/keluar")
def sign_out(request: Request, _console: FormSession) -> Response:
    response = go_to(request, SIGN_IN)
    end_session(response)
    return response


@router.get("")
def show_list(
    request: Request,
    console: CurrentSession,
    session: DatabaseSession,
    status: str = "",
    halaman: str = "",
) -> Response:
    chosen = status if status in display.STATUSES else None
    counts = count_by_status(session)
    total = counts.get(chosen, 0) if chosen else sum(counts.values())
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(int(halaman), pages) if halaman.isdecimal() and len(halaman) < 10 else 1
    page = max(page, 1)
    applications = list_applications(
        session, status=chosen, limit=PAGE_SIZE, offset=(page - 1) * PAGE_SIZE
    )
    rows = [
        {
            "id": application.id,
            "name": mask_text(application.full_name),
            "amount": application.requested_amount,
            "tenor": application.tenor_months,
            "status": application.status,
            "recommendation": (
                application.recommendation.decision if application.recommendation else None
            ),
            "submitted_at": application.submitted_at,
        }
        for application in applications
    ]
    return render(
        request,
        "list.html",
        console=console,
        rows=rows,
        counts=counts,
        chosen=chosen,
        total=total,
        page=page,
        pages=pages,
    )


@router.get("/pengajuan/{id}")
def show_application(
    request: Request,
    console: CurrentSession,
    application_id: ApplicationId,
    session: DatabaseSession,
) -> Response:
    return _detail_page(request, console, session, application_id)


@router.post("/pengajuan/{id}/keputusan")
def decide(
    request: Request,
    console: FormSession,
    application_id: ApplicationId,
    session: DatabaseSession,
    now: Now,
    decision: Annotated[OfficerDecision, Form()],
    note: Annotated[str, Form()] = "",
) -> Response:
    # Browsers send line breaks as two characters but count them as one.
    note = note.replace("\r\n", "\n")
    try:
        data = DecisionCreate.model_validate({"decision": decision, "note": note})
    except ValidationError:
        message = Message("error", NOTE_TOO_LONG)
        return _detail_page(request, console, session, application_id, 422, message)

    def act() -> str:
        decide_application(
            session,
            application_id,
            action=data.decision,
            officer_id=console.officer,
            note=data.note,
            now=now,
        )
        if data.decision == "approve":
            return "Pengajuan disetujui. Petugas lain sekarang dapat mencairkan pinjamannya."
        return "Pengajuan ditolak."

    return _act(request, console, session, application_id, act)


@router.post("/pengajuan/{id}/pencairan")
def disburse(
    request: Request,
    console: FormSession,
    application_id: ApplicationId,
    session: DatabaseSession,
    now: Now,
    idempotency_key: Annotated[str, Form(min_length=1, max_length=100)],
) -> Response:
    def act() -> str:
        disbursement, _ = disburse_application(
            session,
            application_id,
            officer_id=console.officer,
            idempotency_key=idempotency_key,
            now=now,
        )
        return f"Pinjaman dicairkan dengan referensi {disbursement.reference}."

    return _act(request, console, session, application_id, act, idempotency_key)


def _act(
    request: Request,
    console: ConsoleSession,
    session: Session,
    application_id: UUID,
    act: Callable[[], str],
    idempotency_key: str | None = None,
) -> Response:
    """Do the action, then show the page with a message and with what is stored now (FR-008)."""
    try:
        status_code, message = 200, Message("success", act())
    except (ActionRefused, InvalidTransition) as exc:
        status_code, message = refusal(exc)
    return _detail_page(
        request, console, session, application_id, status_code, message, idempotency_key
    )


def _detail_page(
    request: Request,
    console: ConsoleSession,
    session: Session,
    application_id: UUID,
    status_code: int = 200,
    message: Message | None = None,
    idempotency_key: str | None = None,
) -> Response:
    record = get_application(session, application_id)
    final_check = load_final_check(session, application_id)
    # The model of the JSON API: it masks every identifier, so the template never sees a full one.
    application = ApplicationOut.from_record(record)
    steps = application.agent_run.trace if application.agent_run else []
    return render(
        request,
        "detail.html",
        status_code,
        console=console,
        application=application,
        message=message,
        identity=final_check.identity_result if final_check else None,
        actions=set(OFFICER_ACTIONS.get(record.status, {}).values()),
        needs_note=approval_needs_a_note(session, application_id),
        # One key for every press of "Cairkan" on this page, also after a refused try (FR-007).
        idempotency_key=idempotency_key or uuid4().hex,
        attempts=[
            (number, list(group)) for number, group in groupby(steps, lambda step: step.attempt)
        ],
    )
