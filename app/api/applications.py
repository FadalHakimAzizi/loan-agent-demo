"""HTTP endpoints for submitting and reviewing loan applications."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.dependencies import ApplicationId
from app.api.errors import error_item, validation_error_response
from app.api.officers import CurrentOfficer
from app.api.schemas import ApplicationCreate, ApplicationCreatedOut, ApplicationOut, EvaluationOut
from app.applications import FutureBirthDate, get_application, submit_application
from app.clock import get_now
from app.db.session import get_session
from app.usage import one_submission

router = APIRouter()


@router.post(
    "/applications",
    response_model=ApplicationCreatedOut,
    status_code=201,
    responses={
        429: {"description": "The daily limit of this visitor is reached."},
        503: {"description": "The lending policy is invalid or unavailable."},
    },
)
def create_application(
    request: Request,
    data: ApplicationCreate,
    session: Annotated[Session, Depends(get_session)],
    now: Annotated[datetime, Depends(get_now)],
) -> ApplicationCreatedOut | JSONResponse:
    try:
        with one_submission(request, now):
            application, evaluation = submit_application(session, data.to_domain(), now)
    except FutureBirthDate:
        return validation_error_response(
            [error_item("future_date", "Birth date must not be in the future.", "birth_date")]
        )
    return ApplicationCreatedOut(
        id=application.id,
        status=application.status,
        application_date=application.application_date,
        evaluation=EvaluationOut.from_record(evaluation),
    )


@router.get(
    "/applications/{id}",
    response_model=ApplicationOut,
    responses={
        401: {"description": "Not a known officer with their own key."},
        404: {"description": "Application not found."},
    },
)
def read_application(
    _officer_id: CurrentOfficer,
    application_id: ApplicationId,
    session: Annotated[Session, Depends(get_session)],
) -> ApplicationOut:
    return ApplicationOut.from_record(get_application(session, application_id))
