"""The FastAPI application and its public error responses."""

import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.applications import router as applications_router
from app.api.errors import error_item, error_response, validation_error_response
from app.domain.masking import mask_text
from app.domain.policy import PolicyError
from app.logging_setup import configure_logging
from app.settings import get_settings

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


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    configure_logging(get_settings().log_level)
    yield


def create_app() -> FastAPI:
    application = FastAPI(title="Demo Lending API", lifespan=lifespan)
    application.add_exception_handler(RequestValidationError, validation_error_handler)
    application.add_exception_handler(PolicyError, policy_error_handler)
    application.include_router(applications_router)
    return application


app = create_app()
