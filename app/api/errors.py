"""The error body used by every error response (contracts/http-api.md).

    {"errors": [{"field": "nik", "code": "nik_format", "message": "..."}]}

Error bodies never contain submitted values, so a malformed NIK is never echoed back.
"""

import logging
from typing import Any

from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


def error_item(code: str, message: str, field: str | None = None) -> dict[str, Any]:
    return {"field": field, "code": code, "message": message}


def error_response(
    status_code: int, code: str, message: str, field: str | None = None
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code, content={"errors": [error_item(code, message, field)]}
    )


def validation_error_response(errors: list[dict[str, Any]]) -> JSONResponse:
    fields_and_codes = [(error["field"], error["code"]) for error in errors]
    logger.info("Application request rejected: fields_and_codes=%s", fields_and_codes)
    return JSONResponse(status_code=422, content={"errors": errors})


def not_found_response() -> JSONResponse:
    """The same body for an unknown identifier and for a value that is not an identifier."""
    return error_response(404, "not_found", "Application not found.")
