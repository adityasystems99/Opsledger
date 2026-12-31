"""What the runtime role (the login the application uses) can and cannot do to records.

``db`` is a session logged in as the runtime role; ``migration_db`` as the schema owner.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.base import Base
from app.seed.runner import purge_workspace
from app.seed.scenarios import TEMPLATE_SLUG
from tests.conftest import rejected, scalar

pytestmark = pytest.mark.integration


def append_only_tables(db: Session) -> list[str]:
    return list(
        db.scalars(
            text(
                "SELECT DISTINCT c.relname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
                "JOIN pg_proc p ON p.oid = t.tgfoid WHERE p.proname = 'opsledger_forbid_mutation' "
                "ORDER BY 1"
            )
        )
    )


def test_the_runtime_role_is_not_privileged(db: Session) -> None:
    row = db.execute(
        text(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls FROM pg_roles "
            "WHERE rolname = session_user"
        )
    ).one()
    assert tuple(row) == (False, False, False, False)
    assert scalar(db, "SELECT count(*) FROM pg_tables WHERE tableowner = session_user") == 0


def test_the_runtime_role_cannot_change_any_append_only_table(db: Session) -> None:
    tables = append_only_tables(db)
    assert {"financial_ledger_entries", "approval_events", "policy_clauses"} <= set(tables)
    allowed = [
        f"{table}:{privilege}"
        for table in tables
        for privilege in ("UPDATE", "DELETE", "TRUNCATE")
        if scalar(db, "SELECT has_table_privilege(session_user, :t, :p)", t=table, p=privilege)
    ]
    assert allowed == []


def test_the_runtime_role_can_read_and_add_to_every_table(db: Session) -> None:
    missing = [
        f"{table}:{privilege}"
        for table in sorted(Base.metadata.tables)
        for privilege in ("SELECT", "INSERT")
        if not scalar(db, "SELECT has_table_privilege(session_user, :t, :p)", t=table, p=privilege)
    ]
    assert missing == []


def test_the_purge_setting_gives_the_runtime_role_nothing(db: Session) -> None:
    db.execute(text("SET LOCAL opsledger.allow_purge = 'on'"))
    with rejected(db, "permission denied|append-only|not allowed"):
        db.execute(text("DELETE FROM financial_ledger_entries"))


def test_the_runtime_role_cannot_purge_a_workspace(db: Session) -> None:
    """A cascade runs with the table owner's rights, so the trigger checks who logged in."""
    with rejected(db, "append-only|cannot be deleted"):
        purge_workspace(db, TEMPLATE_SLUG)
    assert scalar(db, "SELECT count(*) FROM workspaces") == 1


def test_the_owner_can_still_purge_a_workspace(migration_db: Session) -> None:
    assert purge_workspace(migration_db, TEMPLATE_SLUG)
    assert scalar(migration_db, "SELECT count(*) FROM refund_transactions") == 0
    assert scalar(migration_db, "SELECT count(*) FROM financial_ledger_entries") == 0
