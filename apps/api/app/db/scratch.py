"""Throwaway databases for tests and evaluations.

The name is always derived from the given database by adding a suffix, so the source
database itself can never be dropped.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, make_url, text

from app.db.session import sqlalchemy_url


@contextmanager
def scratch_database(database_url: str, suffix: str) -> Iterator[str]:
    """Create an empty ``<database>_<suffix>``, yield its URL, then drop it."""
    url = make_url(sqlalchemy_url(database_url))
    name = f"{url.database}_{suffix}"
    if not suffix or not re.fullmatch(r"[A-Za-z0-9_]{1,63}", name):
        raise ValueError(f"unsafe scratch database name: {name!r}")
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{name}"'))
        try:
            yield url.set(database=name).render_as_string(hide_password=False)
        finally:
            with admin.connect() as conn:
                conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    finally:
        admin.dispose()
