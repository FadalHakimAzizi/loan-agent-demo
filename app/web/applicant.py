"""Pages for applicants: the form, the confirmation, and the status page. No sign-in needed."""

import re
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request, Response
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.api.dependencies import ApplicationId
from app.api.schemas import ApplicationCreate
from app.applications import FutureBirthDate, get_application, submit_application
from app.clock import get_now
from app.db.models import Application
from app.db.session import get_session
from app.usage import VisitorLimitReached, ai_quota_is_used_up, one_submission
from app.web.demo_applicants import DEMO_APPLICANTS
from app.web.messages import (
    AI_QUOTA_USED_UP,
    FIELD_ERRORS,
    FUTURE_BIRTH_DATE,
    visitor_limit,
)
from app.web.pages import PageRoute, go_to, render

router = APIRouter(route_class=PageRoute, include_in_schema=False)

# "20000000" or "20.000.000". Longer numbers are refused by the limits of ApplicationCreate.
_WHOLE_NUMBER = re.compile(r"[0-9]{1,18}|[0-9]{1,3}(\.[0-9]{3}){1,5}")


class ApplicantForm(BaseModel):
    """What the visitor typed, unchanged, so a refused form can be shown again."""

    full_name: str = ""
    nik: str = ""
    birth_date: str = ""
    monthly_income: str = ""
    requested_amount: str = ""
    tenor_months: str = ""
    purpose: str = ""

    def to_request(self) -> ApplicationCreate:
        return ApplicationCreate.model_validate(
            {
                "full_name": self.full_name,
                "nik": self.nik.strip(),
                "birth_date": self.birth_date.strip(),
                "monthly_income": _whole_number(self.monthly_income),
                "requested_amount": _whole_number(self.requested_amount),
                "tenor_months": _whole_number(self.tenor_months),
                # Browsers send line breaks as two characters but count them as one.
                "purpose": self.purpose.replace("\r\n", "\n").strip(),
            }
        )


def _whole_number(text: str) -> int | str:
    """The number, or the text itself, which ApplicationCreate then refuses."""
    text = text.strip()
    return int(text.replace(".", "")) if _WHOLE_NUMBER.fullmatch(text) else text


@router.get("/")
def home(request: Request) -> Response:
    return go_to(request, "/ajukan")


@router.get("/ajukan")
def show_form(request: Request, contoh: str = "") -> Response:
    demo = DEMO_APPLICANTS.get(contoh)
    form = ApplicantForm.model_validate(demo, from_attributes=True) if demo else ApplicantForm()
    return _form_page(request, form, chosen=contoh)


@router.post("/ajukan")
def submit_form(
    request: Request,
    form: Annotated[ApplicantForm, Form()],
    session: Annotated[Session, Depends(get_session)],
    now: Annotated[datetime, Depends(get_now)],
) -> Response:
    try:
        data = form.to_request().to_domain()
        with one_submission(request, now):
            application, _ = submit_application(session, data, now)
    except ValidationError as exc:
        fields = {str(error["loc"][0]) for error in exc.errors(include_input=False)}
        return _form_page(request, form, errors={field: FIELD_ERRORS[field] for field in fields})
    except FutureBirthDate:
        return _form_page(request, form, errors={"birth_date": FUTURE_BIRTH_DATE})
    except VisitorLimitReached as exc:
        return _form_page(request, form, refusal=visitor_limit(exc.limit))
    return go_to(request, f"/ajukan/diterima/{application.id}")


@router.get("/ajukan/diterima/{id}")
def show_confirmation(
    request: Request,
    application_id: ApplicationId,
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    application = get_application(session, application_id)
    return render(
        request,
        "confirmation.html",
        reference=application.id,
        quota_note=_quota_note(application),
    )


@router.get("/status/{id}")
def show_status(
    request: Request,
    application_id: ApplicationId,
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    application = get_application(session, application_id)
    # Only these values reach the template, so it cannot show anything about the review (spec 006,
    # FR-016). The used-up quota is the one exception (spec 007, FR-008).
    return render(
        request,
        "status.html",
        reference=application.id,
        submitted_at=application.submitted_at,
        amount=application.requested_amount,
        tenor=application.tenor_months,
        status=application.status,
        quota_note=_quota_note(application),
    )


def _quota_note(application: Application) -> str | None:
    """Say it when no AI reviews this application because today's budget is used up."""
    if application.status == "submitted":
        used_up = ai_quota_is_used_up()
    else:
        recommendation = application.recommendation
        used_up = (
            application.status == "pending_approval"
            and recommendation is not None
            and recommendation.failure_code == "usage_limit"
        )
    return AI_QUOTA_USED_UP if used_up else None


def _form_page(
    request: Request,
    form: ApplicantForm,
    *,
    chosen: str = "",
    errors: dict[str, str] | None = None,
    refusal: str | None = None,
) -> Response:
    return render(
        request,
        "form.html",
        429 if refusal else 422 if errors else 200,
        demos=DEMO_APPLICANTS.values(),
        form=form,
        errors=errors or {},
        refusal=refusal,
        chosen=chosen,
    )
