"""Who is calling: a demo officer with their own key (contracts/http-api.md, Officer identity)."""

import hmac
from typing import Annotated

from fastapi import Depends
from fastapi.security import APIKeyHeader

from app.settings import get_settings

_officer_id_header = APIKeyHeader(
    name="X-Officer-Id", scheme_name="Officer identity", auto_error=False
)
_officer_key_header = APIKeyHeader(
    name="X-Officer-Key", scheme_name="Officer key", auto_error=False
)


class OfficerNotRecognized(Exception):
    """No headers, an unknown officer, or a key that is not this officer's own."""


def is_officer(officer_id: str, key: str) -> bool:
    expected = get_settings().officer_keys.get(officer_id)
    if expected is None:
        return False
    return hmac.compare_digest(key.encode(), expected.get_secret_value().encode())


def current_officer(
    officer_id: Annotated[str | None, Depends(_officer_id_header)],
    officer_key: Annotated[str | None, Depends(_officer_key_header)],
) -> str:
    """Return the officer's identity. Every failure looks the same to the caller."""
    if officer_id is None or officer_key is None or not is_officer(officer_id, officer_key):
        raise OfficerNotRecognized
    return officer_id


CurrentOfficer = Annotated[str, Depends(current_officer)]
