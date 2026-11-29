"""The HTTP endpoint for a new loan application."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.errors import error_response
from app.api.schemas import ApplicationCreate, ApplicationCreatedOut, EvaluationOut
from app.applications import FutureBirthDate, submit_application
from app.clock import get_now
from app.db.session import get_session

router = APIRouter()


@router.post("/applications", response_model=ApplicationCreatedOut, status_code=201)
def create_application(
    data: ApplicationCreate,
    session: Annotated[Session, Depends(get_session)],
    now: Annotated[datetime, Depends(get_now)],
) -> ApplicationCreatedOut | JSONResponse:
    try:
        application, evaluation = submit_application(session, data.to_domain(), now)
    except FutureBirthDate:
        return error_response(
            422, "future_date", "Birth date must not be in the future.", "birth_date"
        )
    return ApplicationCreatedOut(
        id=application.id,
        status=application.status,
        application_date=application.application_date,
        evaluation=EvaluationOut.from_record(evaluation),
    )
