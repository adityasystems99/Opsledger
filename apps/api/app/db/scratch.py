"""Uniquely named throwaway databases for evaluations."""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

from sqlalchemy import create_engine, make_url, text

from app.db.session import sqlalchemy_url


@contextmanager
def scratch_database(
    database_url: str,
    suffix: str,
    *,
    admin_database_url: str,
    owner_database_url: str,
) -> Iterator[str]:
    """Create an empty, unique scratch database, yield its URL, then drop that database."""
    runtime_url = make_url(sqlalchemy_url(database_url))
    admin_url = make_url(sqlalchemy_url(admin_database_url))
    owner_url = make_url(sqlalchemy_url(owner_database_url))
    if runtime_url.database is None:
        raise ValueError("scratch database URL must name a database")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", suffix):
        raise ValueError(f"unsafe scratch database suffix: {suffix!r}")
    tail = f"_{suffix}_{uuid4().hex[:10]}"
    name = f"{runtime_url.database[: 63 - len(tail)]}{tail}"
    if owner_url.username is None:
        raise ValueError("scratch database owner URL must name its role")
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    quote = admin.dialect.identifier_preparer.quote
    created = False
    try:
        with admin.connect() as conn:
            conn.execute(text(f"CREATE DATABASE {quote(name)} OWNER {quote(owner_url.username)}"))
        created = True
        extension_engine = create_engine(admin_url.set(database=name), isolation_level="AUTOCOMMIT")
        with extension_engine.connect() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        extension_engine.dispose()
        yield runtime_url.set(database=name).render_as_string(hide_password=False)
    finally:
        if created:
            with admin.connect() as conn:
                conn.execute(text(f"DROP DATABASE IF EXISTS {quote(name)} WITH (FORCE)"))
        admin.dispose()
