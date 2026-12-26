"""Dependencies shared by the routes."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends

from app.applications import ApplicationNotFound


def application_id(id: str) -> UUID:
    """A value that is not an identifier gets the same answer as an unknown application."""
    try:
        return UUID(id)
    except ValueError:
        raise ApplicationNotFound from None


ApplicationId = Annotated[UUID, Depends(application_id)]
