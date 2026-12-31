"""Migration from an empty database and structural integrity of the schema."""

from __future__ import annotations

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import QueuePool

from app.db.base import Base
from app.db.models.policy import EMBEDDING_DIMENSIONS
from app.db.session import make_engine
from app.security.taint import UNTRUSTED_COLUMNS
from tests.conftest import alembic_config, rejected, scalar

pytestmark = pytest.mark.integration

REQUIRED_TABLES = {
    "workspaces", "customers", "customer_accounts", "account_tiers", "addresses",
    "orders", "order_items", "shipments", "shipment_events", "product_snapshots",
    "refund_requests", "refund_items", "refund_transactions", "payment_records",
    "financial_ledger_entries", "idempotency_records",
    "complaint_cases", "complaint_messages", "damage_claims", "claim_evidence",
    "claim_assessments",
    "policy_documents", "policy_versions", "policy_clauses", "policy_relationships",
    "policy_retrieval_metadata",
    "approval_requests", "approval_events", "security_events", "audit_events",
    "transaction_events", "provider_transactions", "provider_calls",
    "conversation_sessions", "agent_traces", "agent_tool_events", "evaluation_runs",
    "evaluation_results",
}  # fmt: skip


def test_migrates_from_empty_database_and_back(empty_database_url: str) -> None:
    cfg = alembic_config(empty_database_url)
    command.upgrade(cfg, "head")
    engine = make_engine(empty_database_url)
    try:
        tables = set(inspect(engine).get_table_names()) - {"alembic_version"}
        assert tables == REQUIRED_TABLES
        command.downgrade(cfg, "base")
        assert set(inspect(engine).get_table_names()) == {"alembic_version"}
        command.upgrade(cfg, "head")
        assert set(inspect(engine).get_table_names()) - {"alembic_version"} == REQUIRED_TABLES
    finally:
        engine.dispose()


def test_models_match_migrations(empty_database_url: str) -> None:
    """Autogenerate finds no difference between the models and the migrated schema."""
    cfg = alembic_config(empty_database_url)
    command.upgrade(cfg, "head")
    command.check(cfg)


def test_single_linear_migration_history() -> None:
    script = ScriptDirectory.from_config(alembic_config("postgresql://unused/unused"))
    assert len(script.get_heads()) == 1
    revisions = [r.revision for r in script.walk_revisions()]
    assert revisions == sorted(revisions, reverse=True)


def test_models_define_every_required_table() -> None:
    assert set(Base.metadata.tables) == REQUIRED_TABLES


def test_every_table_has_a_primary_key_and_uuid_keys(db: Session) -> None:
    inspector = inspect(db.connection())
    for table in sorted(REQUIRED_TABLES):
        pk = inspector.get_pk_constraint(table)["constrained_columns"]
        assert pk, f"{table} has no primary key"
        if table != "account_tiers":
            column = {c["name"]: c for c in inspector.get_columns(table)}[pk[0]]
            assert str(column["type"]).upper() == "UUID", f"{table}.{pk[0]} is not a UUID"


def test_no_floating_point_columns(db: Session) -> None:
    rows = db.execute(
        text(
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = 'public' AND data_type IN ('real', 'double precision')"
        )
    ).all()
    assert rows == []


def test_money_columns_are_numeric_14_2(db: Session) -> None:
    money_columns = db.execute(
        text(
            "SELECT table_name, column_name, numeric_precision, numeric_scale "
            "FROM information_schema.columns WHERE table_schema = 'public' "
            "AND (column_name LIKE '%amount' OR column_name IN "
            "('unit_price', 'list_price', 'line_total', 'min_trailing_year_spend')) "
            "AND data_type = 'numeric'"
        )
    ).all()
    assert money_columns, "no money columns found"
    assert {(p, s) for _, _, p, s in money_columns} == {(14, 2)}
    every_numeric = db.execute(
        text(
            "SELECT DISTINCT numeric_precision, numeric_scale FROM information_schema.columns "
            "WHERE table_schema = 'public' AND data_type = 'numeric'"
        )
    ).all()
    assert every_numeric == [(14, 2)]
    not_numeric = db.execute(
        text(
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = 'public' AND column_name LIKE '%amount' "
            "AND data_type <> 'numeric'"
        )
    ).all()
    assert not_numeric == []


def test_all_timestamps_are_timezone_aware(db: Session) -> None:
    naive = db.execute(
        text(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND data_type = 'timestamp without time zone'"
        )
    ).all()
    assert naive == []
    assert scalar(db, "SHOW TIME ZONE") == "UTC"


def test_every_foreign_key_has_a_usable_index(db: Session) -> None:
    """Unindexed foreign keys make joins and cascading deletes scan whole tables."""
    inspector = inspect(db.connection())
    missing = []
    for table in sorted(REQUIRED_TABLES):
        indexed = [tuple(ix["column_names"]) for ix in inspector.get_indexes(table)]
        indexed += [tuple(u["column_names"]) for u in inspector.get_unique_constraints(table)]
        indexed.append(tuple(inspector.get_pk_constraint(table)["constrained_columns"]))
        for fk in inspector.get_foreign_keys(table):
            cols = tuple(fk["constrained_columns"])
            # Composite (workspace_id, x_id) keys are served by an index leading with x_id or
            # with the full column list; an index leading with workspace_id alone is not enough
            # for the non-workspace column, so require one of the FK's columns to lead an index
            # and, for composites, that the leading column is not just workspace_id.
            leading = {ix[0] for ix in indexed if ix}
            usable = leading & (set(cols) - {"workspace_id"} if len(cols) > 1 else set(cols))
            if not usable:
                missing.append(f"{table}{cols}")
    assert missing == []


def test_constraint_names_fit_postgres_limit_and_are_stable(db: Session) -> None:
    longest = scalar(db, "SELECT max(length(conname)) FROM pg_constraint")
    assert isinstance(longest, int) and longest <= 63
    names = db.execute(
        text(
            "SELECT conname FROM pg_constraint WHERE connamespace = 'public'::regnamespace "
            "AND contype IN ('p', 'f', 'u', 'c') AND conrelid <> 'alembic_version'::regclass"
        )
    ).scalars()
    bad = [n for n in names if not n.startswith(("pk_", "fk_", "uq_", "ck_"))]
    assert bad == []


def test_expected_integrity_triggers_exist(db: Session) -> None:
    triggers = set(
        db.execute(text("SELECT tgname FROM pg_trigger WHERE NOT tgisinternal")).scalars()
    )
    for table in (
        "shipment_events", "complaint_messages", "claim_assessments", "approval_events",
        "transaction_events", "financial_ledger_entries", "security_events", "audit_events",
        "policy_documents", "policy_versions", "policy_clauses", "policy_relationships",
    ):  # fmt: skip
        assert f"{table}_append_only" in triggers
        assert f"{table}_no_truncate" in triggers
    assert {
        "refund_transactions_guard",
        "refund_requests_derive_executed_amount",
        "financial_ledger_entries_balanced",
    } <= triggers


def test_pgvector_column_has_expected_dimensions(db: Session) -> None:
    sql = (
        "SELECT atttypmod FROM pg_attribute WHERE attrelid = 'policy_retrieval_metadata'::regclass "
        "AND attname = 'embedding'"
    )
    assert scalar(db, sql) == EMBEDDING_DIMENSIONS


def test_untrusted_columns_are_marked_in_the_database(db: Session) -> None:
    """Every column commented UNTRUSTED is in the taint registry, and the reverse."""
    commented = {
        (r.table_name, r.column_name)
        for r in db.execute(
            text(
                "SELECT c.relname AS table_name, a.attname AS column_name "
                "FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
                "JOIN pg_description d ON d.objoid = a.attrelid AND d.objsubid = a.attnum "
                "WHERE c.relnamespace = 'public'::regnamespace AND d.description LIKE 'UNTRUSTED%'"
            )
        )
    }
    assert commented == set(UNTRUSTED_COLUMNS)


def test_exactly_three_tools_are_admitted_by_the_tool_event_constraint(db: Session) -> None:
    definition = scalar(
        db,
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conname = 'ck_agent_tool_events_tool_name_is_exposed_tool'",
    )
    assert isinstance(definition, str)
    for name in ("lookup_order", "check_eligibility", "execute_refund"):
        assert f"'{name}'" in definition
    assert definition.count("'") == 6  # three quoted names, nothing else


def test_no_connections_are_leaked_between_tests(engine: Engine) -> None:
    pool = engine.pool
    assert isinstance(pool, QueuePool)
    assert pool.checkedout() == 0


def test_runtime_role_is_not_superuser_or_migration_owner(db: Session) -> None:
    identity = db.execute(
        text(
            "SELECT current_user, r.rolsuper, pg_has_role(current_user, "
            "'opsledger_migrator', 'MEMBER') FROM pg_roles r WHERE r.rolname = current_user"
        )
    ).one()
    assert tuple(identity) == ("opsledger_app", False, False)
    owner = scalar(
        db,
        "SELECT pg_get_userbyid(c.relowner) FROM pg_class c "
        "WHERE c.oid = 'public.audit_events'::regclass",
    )
    assert owner == "opsledger_migrator"


@pytest.mark.parametrize("privilege", ["UPDATE", "DELETE"])
@pytest.mark.parametrize("table", ["audit_events", "security_events"])
def test_runtime_role_cannot_mutate_protected_audit_tables(
    db: Session, table: str, privilege: str
) -> None:
    allowed = scalar(
        db,
        "SELECT has_table_privilege(current_user, :table_name, :privilege)",
        table_name=f"public.{table}",
        privilege=privilege,
    )
    assert allowed is False
    if privilege == "UPDATE":
        column = "payload" if table == "audit_events" else "details"
        statement = f"UPDATE {table} SET {column} = {column} WHERE false"
    else:
        statement = f"DELETE FROM {table} WHERE false"
    with rejected(db, "permission denied"):
        db.execute(text(statement))
