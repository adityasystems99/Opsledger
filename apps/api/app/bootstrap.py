"""Start-up on a host that gives one database login, not a superuser (Render's Blueprint).

Creates the two lower-privileged roles, runs ``app.cli setup``, then replaces this process with
the API, which is given only the runtime role's URL. Safe to run on every start.

With ``--setup-only`` it prepares the database and exits. That is for a host that starts the
API itself, such as Vercel: run it once from your own machine with the owner URL.
"""

from __future__ import annotations

import os
import sys

import psycopg
from psycopg import sql
from sqlalchemy import make_url

from app import cli

MIGRATOR = "opsledger_migrator"
RUNTIME = "opsledger_app"
# Needed only to prepare the database. The API process never sees them.
BOOTSTRAP_ONLY = (
    "DATABASE_OWNER_URL",
    "MIGRATION_DATABASE_URL",
    "MIGRATION_DB_PASSWORD",
    "APP_DB_PASSWORD",
)


def role_url(owner_url: str, role: str, password: str) -> str:
    url = make_url(owner_url).set(username=role, password=password)
    return url.render_as_string(hide_password=False)


def provision(owner_url: str, passwords: dict[str, str]) -> None:
    """The roles and grants of docker/init-db-roles.sh, without needing a superuser."""
    libpq = make_url(owner_url).set(drivername="postgresql")
    with psycopg.connect(libpq.render_as_string(hide_password=False), autocommit=True) as db:
        database = sql.Identifier(db.info.dbname)
        migrator, runtime = sql.Identifier(MIGRATOR), sql.Identifier(RUNTIME)
        db.execute("CREATE EXTENSION IF NOT EXISTS vector")
        for role, password in passwords.items():
            known = db.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
            statement = sql.SQL(
                "ALTER ROLE {} LOGIN PASSWORD {}"
                if known
                else "CREATE ROLE {} LOGIN NOINHERIT PASSWORD {}"
            )
            db.execute(statement.format(sql.Identifier(role), sql.Literal(password)))
        db.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}, {}").format(database, migrator, runtime)
        )
        owner = db.execute(
            "SELECT nspowner::regrole::text FROM pg_namespace WHERE nspname = 'public'"
        ).fetchone()
        if owner != (MIGRATOR,):
            db.execute(sql.SQL("GRANT CREATE ON DATABASE {} TO {}").format(database, migrator))
            db.execute(sql.SQL("GRANT {} TO CURRENT_USER").format(migrator))
            db.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
            db.execute(sql.SQL("ALTER SCHEMA public OWNER TO {}").format(migrator))


def main(argv: list[str] | None = None) -> None:
    owner_url = os.environ["DATABASE_OWNER_URL"]
    passwords = {
        MIGRATOR: os.environ["MIGRATION_DB_PASSWORD"],
        RUNTIME: os.environ["APP_DB_PASSWORD"],
    }
    provision(owner_url, passwords)
    os.environ["MIGRATION_DATABASE_URL"] = role_url(owner_url, MIGRATOR, passwords[MIGRATOR])
    os.environ["DATABASE_URL"] = role_url(owner_url, RUNTIME, passwords[RUNTIME])
    if cli.main(["setup"]) != 0:
        raise SystemExit("error: database setup failed")
    if "--setup-only" in (sys.argv[1:] if argv is None else argv):
        print(f"database ready; give the API the {RUNTIME} login")
        return
    for name in BOOTSTRAP_ONLY:
        os.environ.pop(name, None)
    sys.stdout.flush()
    server = [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory"]
    # A container must listen on all interfaces; exec keeps the API as the main process.
    host, port = "0.0.0.0", os.getenv("PORT", "8000")  # noqa: S104
    os.execv(sys.executable, [*server, "--host", host, "--port", port])  # noqa: S606


if __name__ == "__main__":
    main()
