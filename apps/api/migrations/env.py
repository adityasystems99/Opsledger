"""Alembic environment: online migrations only, one transaction per run."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context

import app.db.models  # noqa: F401  (registers every table)
from app.config import Settings
from app.db.base import Base
from app.db.session import make_engine

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def database_url() -> str:
    injected = config.attributes.get("database_url")
    if injected:
        return str(injected)
    migration_url = Settings().migration_database_url  # type: ignore[call-arg]
    if migration_url is None:
        raise RuntimeError("MIGRATION_DATABASE_URL must be set to run database migrations")
    return migration_url.get_secret_value()


def run_migrations_online() -> None:
    engine = make_engine(database_url())
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
            transaction_per_migration=False,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline (SQL script) migrations are not supported; run against a database.")
run_migrations_online()
