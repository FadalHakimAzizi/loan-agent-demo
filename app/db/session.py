"""Database engine and sessions.

The engine is created on first use, not at import, so modules can be imported (for example by
unit tests) without a database. get_session() is the FastAPI dependency: one session per request,
always closed afterwards.
"""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.settings import get_settings


@lru_cache
def get_engine() -> Engine:
    # hide_parameters: a database error must not write applicant data to the log.
    # pool_pre_ping: a managed database closes idle connections, so test one before using it.
    return create_engine(get_settings().database_url, hide_parameters=True, pool_pre_ping=True)


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False)


def get_session() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
