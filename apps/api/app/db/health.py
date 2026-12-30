from dataclasses import dataclass

import psycopg

from app.config import Settings


@dataclass(frozen=True)
class DatabaseStatus:
    reachable: bool
    vector_available: bool


def check_database(settings: Settings) -> DatabaseStatus:
    """Report whether the database answers and can provide pgvector."""
    try:
        with psycopg.connect(
            settings.database_url.get_secret_value(),
            connect_timeout=settings.db_connect_timeout_seconds,
        ) as conn:
            row = conn.execute(
                "SELECT EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'vector')"
            ).fetchone()
    except psycopg.Error:
        # The error text can contain the host and user name, so it is not passed on.
        return DatabaseStatus(reachable=False, vector_available=False)
    return DatabaseStatus(reachable=True, vector_available=bool(row and row[0]))
