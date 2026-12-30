"""Shared fixtures.

Database tests never touch the development database. They create ``<name>_test`` (and,
for migration tests, ``<name>_migrations``) next to the database in DATABASE_URL, and drop
them afterwards. Without DATABASE_URL every database test is skipped.

Each test gets a session inside a transaction that is rolled back, so tests cannot affect
one another. Deferred constraints only fire at COMMIT; tests that need them run
``SET CONSTRAINTS ALL IMMEDIATE``.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, make_url, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db.session import make_engine, make_session_factory, session_scope, sqlalchemy_url
from app.policy.corpus import load_corpus
from app.policy.indexing import index_policies
from app.policy.ingest import ingest_corpus
from app.seed.runner import seed_template

API_DIR = Path(__file__).resolve().parents[1]


def _base_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL not set")
    return url


def _create_database(suffix: str) -> tuple[str, Engine]:
    url = make_url(sqlalchemy_url(_base_url()))
    name = f"{url.database}_{suffix}"
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    return url.set(database=name).render_as_string(hide_password=False), admin


def _drop_database(admin: Engine, url: str) -> None:
    name = make_url(url).database
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def alembic_config(url: str) -> Config:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.attributes["database_url"] = url
    cfg.attributes["configure_logger"] = False
    return cfg


@pytest.fixture
def empty_database_url() -> Iterator[str]:
    """A brand-new empty database, dropped after the test."""
    url, admin = _create_database("migrations")
    yield url
    _drop_database(admin, url)


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    """Test database migrated to head, seeded and keyword-indexed once per session."""
    url, admin = _create_database("test")
    command.upgrade(alembic_config(url), "head")
    eng = make_engine(url)
    with session_scope(make_session_factory(eng)) as session:
        ingest_corpus(session, load_corpus())
        seed_template(session)
        index_policies(session)
    yield eng
    eng.dispose()
    _drop_database(admin, url)


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    """A session whose changes are rolled back at the end of the test."""
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@contextmanager
def rejected(session: Session, match: str) -> Iterator[None]:
    """Assert that the block's SQL is refused by the database, then recover the session."""
    nested = session.begin_nested()
    with pytest.raises(DBAPIError, match=match):
        yield
        session.flush()
    nested.rollback()


def scalar(session: Session, sql: str, **params: object) -> object:
    return session.execute(text(sql), params).scalar_one()
