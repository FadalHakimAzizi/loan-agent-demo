"""HTTP endpoints for submitting and reviewing loan applications."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.errors import error_item, not_found_response, validation_error_response
from app.api.schemas import ApplicationCreate, ApplicationCreatedOut, ApplicationOut, EvaluationOut
from app.applications import (
    ApplicationNotFound,
    FutureBirthDate,
    get_application,
    submit_application,
)
from app.clock import get_now
from app.db.session import get_session

router = APIRouter()


@router.post(
    "/applications",
    response_model=ApplicationCreatedOut,
    status_code=201,
    responses={503: {"description": "The lending policy is invalid or unavailable."}},
)
def create_application(
    data: ApplicationCreate,
    session: Annotated[Session, Depends(get_session)],
    now: Annotated[datetime, Depends(get_now)],
) -> ApplicationCreatedOut | JSONResponse:
    try:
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
    responses={404: {"description": "Application not found."}},
)
def read_application(
    id: str, session: Annotated[Session, Depends(get_session)]
) -> ApplicationOut | JSONResponse:
    try:
        application_id = UUID(id)
    except ValueError:
        return not_found_response()

    try:
        application = get_application(session, application_id)
    except ApplicationNotFound:
        return not_found_response()
    return ApplicationOut.from_record(application)
