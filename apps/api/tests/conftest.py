"""Shared fixtures.

Database tests never touch the development database. They create uniquely named databases
through TEST_DATABASE_ADMIN_URL, run migrations as MIGRATION_DATABASE_URL, and connect tests
as DATABASE_URL. Without all three URLs every database test is skipped.

Each test gets a session inside a transaction that is rolled back, so tests cannot affect
one another. Deferred constraints only fire at COMMIT; tests that need them run
``SET CONSTRAINTS ALL IMMEDIATE``.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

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
    for name in ("MIGRATION_DATABASE_URL", "TEST_DATABASE_ADMIN_URL"):
        if not os.environ.get(name):
            pytest.skip(f"{name} not set")
    return url


def _create_database(suffix: str) -> tuple[str, Engine]:
    _base_url()
    admin_url = make_url(sqlalchemy_url(os.environ["TEST_DATABASE_ADMIN_URL"]))
    migration_url = make_url(sqlalchemy_url(os.environ["MIGRATION_DATABASE_URL"]))
    if admin_url.database is None:
        raise ValueError("test database admin URL must name a database")
    tail = f"_{suffix}_{uuid4().hex[:10]}"
    name = f"{admin_url.database[: 63 - len(tail)]}{tail}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    quote = admin.dialect.identifier_preparer.quote
    if migration_url.username is None:
        raise ValueError("migration database URL must name its owner role")
    owner = quote(migration_url.username)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {quote(name)} OWNER {owner}"))
    database_admin_url = admin_url.set(database=name)
    extension_engine = create_engine(database_admin_url, isolation_level="AUTOCOMMIT")
    with extension_engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    extension_engine.dispose()
    return database_admin_url.render_as_string(hide_password=False), admin


def _drop_database(admin: Engine, url: str) -> None:
    name = make_url(url).database
    if name is None:
        raise ValueError("test database URL must name a database")
    quote = admin.dialect.identifier_preparer.quote
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {quote(name)} WITH (FORCE)"))
    admin.dispose()


def alembic_config(url: str) -> Config:
    cfg = Config(str(API_DIR / "alembic.ini"))
    database_name = make_url(url).database
    if database_name is None:
        raise ValueError("migration database URL must name a database")
    migration_url = make_url(sqlalchemy_url(os.environ["MIGRATION_DATABASE_URL"]))
    cfg.attributes["database_url"] = migration_url.set(database=database_name).render_as_string(
        hide_password=False
    )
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
    admin_url, admin = _create_database("test")
    command.upgrade(alembic_config(admin_url), "head")
    runtime_url = make_url(sqlalchemy_url(_base_url())).set(database=make_url(admin_url).database)
    eng = make_engine(runtime_url.render_as_string(hide_password=False))
    with session_scope(make_session_factory(eng)) as session:
        ingest_corpus(session, load_corpus())
        seed_template(session)
        index_policies(session)
    yield eng
    eng.dispose()
    _drop_database(admin, admin_url)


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


@pytest.fixture
def migration_db(engine: Engine) -> Iterator[Session]:
    """A session as the schema owner for testing database triggers independently of grants."""
    database_name = engine.url.database
    if database_name is None:
        raise ValueError("test database engine must name a database")
    migration_url = make_url(sqlalchemy_url(os.environ["MIGRATION_DATABASE_URL"]))
    owner_engine = make_engine(
        migration_url.set(database=database_name).render_as_string(hide_password=False)
    )
    connection = owner_engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()
        owner_engine.dispose()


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
