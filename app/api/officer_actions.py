"""HTTP endpoints for officers: decide on an application and disburse an approved one."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.orm import Session

from app.api.dependencies import ApplicationId
from app.api.officers import CurrentOfficer
from app.api.schemas import (
    DecisionCreate,
    DecisionOut,
    DecisionResultOut,
    DisbursementOut,
    DisbursementResultOut,
)
from app.clock import get_now
from app.db.session import get_session
from app.officer_actions import decide_application, disburse_application

router = APIRouter(
    responses={
        401: {"description": "Not a known officer with their own key."},
        404: {"description": "Application not found."},
        409: {"description": "The action does not fit the current status."},
    }
)


# In both functions the officer comes first: FastAPI resolves dependencies in this order, so an
# unknown caller learns nothing about the application or the request.
@router.post("/applications/{id}/decision")
def create_decision(
    officer_id: CurrentOfficer,
    application_id: ApplicationId,
    data: DecisionCreate,
    session: Annotated[Session, Depends(get_session)],
    now: Annotated[datetime, Depends(get_now)],
) -> DecisionResultOut:
    decision = decide_application(
        session,
        application_id,
        action=data.decision,
        officer_id=officer_id,
        note=data.note,
        now=now,
    )
    return DecisionResultOut(
        application_id=application_id,
        status=decision.decision,
        decision=DecisionOut.from_record(decision),
    )


@router.post(
    "/applications/{id}/disbursement",
    status_code=201,
    responses={
        200: {"model": DisbursementResultOut, "description": "Repeated key: the original result."},
        403: {"description": "The officer who approved the loan cannot disburse it."},
    },
)
def create_disbursement(
    officer_id: CurrentOfficer,
    application_id: ApplicationId,
    idempotency_key: Annotated[str, Header(min_length=1, max_length=100)],
    session: Annotated[Session, Depends(get_session)],
    now: Annotated[datetime, Depends(get_now)],
    response: Response,
) -> DisbursementResultOut:
    disbursement, created = disburse_application(
        session,
        application_id,
        officer_id=officer_id,
        idempotency_key=idempotency_key,
        now=now,
    )
    if not created:
        response.status_code = 200
    return DisbursementResultOut(
        application_id=application_id,
        status="disbursed",
        disbursement=DisbursementOut.from_record(disbursement),
    )
