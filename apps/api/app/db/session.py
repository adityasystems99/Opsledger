"""Engine and session factory.

Transaction boundaries are explicit: callers use ``session_scope`` (commit on success, roll
back on any exception) or ``Session.begin()``. Nothing commits implicitly.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker


def sqlalchemy_url(database_url: str) -> str:
    """Use the psycopg 3 driver for plain ``postgresql://`` URLs."""
    for prefix in ("postgresql://", "postgres://"):
        if database_url.startswith(prefix):
            return "postgresql+psycopg://" + database_url[len(prefix) :]
    return database_url


def make_engine(database_url: str, *, echo: bool = False) -> Engine:
    engine = create_engine(sqlalchemy_url(database_url), echo=echo, pool_pre_ping=True)

    @event.listens_for(engine, "connect")
    def _force_utc(dbapi_connection, _record):  # type: ignore[no-untyped-def]
        # Every timestamp the database renders or parses is in UTC.
        with dbapi_connection.cursor() as cursor:
            cursor.execute("SET TIME ZONE 'UTC'")
        dbapi_connection.commit()

    return engine


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False, autoflush=False)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """One transaction: commit if the block succeeds, roll back if it raises."""
    with factory() as session, session.begin():
        yield session
