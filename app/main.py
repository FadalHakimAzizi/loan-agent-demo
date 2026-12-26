"""The FastAPI application: the JSON API with its error responses, and the web pages."""

import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.agent.worker import agent_workers
from app.api.applications import router as applications_router
from app.api.errors import (
    error_item,
    error_response,
    not_found_response,
    validation_error_response,
)
from app.api.officer_actions import router as officer_actions_router
from app.api.officers import OfficerNotRecognized
from app.applications import ApplicationNotFound
from app.domain.masking import mask_text
from app.domain.policy import PolicyError
from app.domain.status import InvalidTransition
from app.logging_setup import configure_logging
from app.officer_actions import ActionRefused, DifferentOfficerRequired, NoteRequired
from app.settings import get_settings
from app.web.applicant import router as applicant_pages
from app.web.console import router as console_pages
from app.web.pages import STATIC_FOLDER

logger = logging.getLogger(__name__)


def _field_name(location: Sequence[Any]) -> str | None:
    """("body", "nik") -> "nik"; ("body",) -> None. The first part is where the value came from."""
    parts = [mask_text(str(part)) for part in location[1:]]
    return ".".join(parts) or None


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # exc.errors() also holds the submitted value ("input") and extra context ("ctx");
    # both are dropped on purpose.
    errors = [
        error_item(code=error["type"], message=error["msg"], field=_field_name(error["loc"]))
        for error in exc.errors()
    ]
    return validation_error_response(errors)


async def policy_error_handler(_request: Request, exc: PolicyError) -> JSONResponse:
    logger.error("Application evaluation blocked: %s", exc)
    return error_response(
        503, "policy_invalid", "The lending policy is invalid; see the server log."
    )


async def not_found_handler(_request: Request, _exc: ApplicationNotFound) -> JSONResponse:
    return not_found_response()


async def officer_handler(_request: Request, _exc: OfficerNotRecognized) -> JSONResponse:
    return error_response(
        401, "officer_not_recognized", "This needs a known officer and that officer's own key."
    )


async def invalid_transition_handler(_request: Request, exc: InvalidTransition) -> JSONResponse:
    return error_response(409, "invalid_transition", exc.message)


async def action_refused_handler(_request: Request, exc: ActionRefused) -> JSONResponse:
    match exc:
        case NoteRequired():
            return error_response(422, exc.code, exc.message, field="note")
        case DifferentOfficerRequired():
            return error_response(403, exc.code, exc.message)
        case _:
            return error_response(409, exc.code, exc.message)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    configure_logging(get_settings().log_level)
    with agent_workers():
        yield


def create_app() -> FastAPI:
    application = FastAPI(title="Demo Lending API", lifespan=lifespan)
    application.add_exception_handler(RequestValidationError, validation_error_handler)
    application.add_exception_handler(PolicyError, policy_error_handler)
    application.add_exception_handler(ApplicationNotFound, not_found_handler)
    application.add_exception_handler(OfficerNotRecognized, officer_handler)
    application.add_exception_handler(InvalidTransition, invalid_transition_handler)
    application.add_exception_handler(ActionRefused, action_refused_handler)
    application.include_router(applications_router)
    application.include_router(officer_actions_router)
    application.include_router(applicant_pages)
    application.include_router(console_pages)
    application.mount("/static", StaticFiles(directory=STATIC_FOLDER), name="static")
    return application


app = create_app()
