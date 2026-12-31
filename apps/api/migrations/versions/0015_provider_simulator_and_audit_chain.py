"""payment simulator records and an audit hash chain

The simulator's tables stand for an external provider. ``audit_events`` gains a SHA-256
chain computed by the database, one chain per workspace (and one for global events).

Revision ID: 0015
Revises: 0014
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RUNTIME_ROLE = "opsledger_app"
SEARCH_PATH = "pg_catalog, public, pg_temp"
_OPERATIONS = "operation IN ('REFUND', 'CANCEL_SHIPMENT')"


def _common() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("operation", sa.String(16), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]  # fmt: skip


def upgrade() -> None:
    op.create_table(
        "provider_transactions",
        *_common(),
        sa.Column("reference", sa.String(64), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=True),
        sa.CheckConstraint(_OPERATIONS, name=op.f("ck_provider_transactions_operation_valid")),
        sa.CheckConstraint(
            "amount IS NULL OR (amount > 0 AND amount <> 'NaN')",
            name=op.f("ck_provider_transactions_amount_valid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_provider_transactions")),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], ondelete="CASCADE",
            name=op.f("fk_provider_transactions_workspace_id_workspaces"),
        ),
        sa.UniqueConstraint(
            "idempotency_key", name=op.f("uq_provider_transactions_idempotency_key")
        ),
        sa.UniqueConstraint("reference", name=op.f("uq_provider_transactions_reference")),
    )  # fmt: skip
    op.create_index(
        op.f("ix_provider_transactions_workspace_id"), "provider_transactions", ["workspace_id"]
    )
    op.create_table(
        "provider_calls",
        *_common(),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.CheckConstraint(_OPERATIONS, name=op.f("ck_provider_calls_operation_valid")),
        sa.CheckConstraint(
            "outcome IN ('OK', 'HTTP_503', 'TIMEOUT')",
            name=op.f("ck_provider_calls_outcome_valid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_provider_calls")),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], ondelete="CASCADE",
            name=op.f("fk_provider_calls_workspace_id_workspaces"),
        ),
    )  # fmt: skip
    op.create_index(op.f("ix_provider_calls_workspace_id"), "provider_calls", ["workspace_id"])
    op.create_index(
        op.f("ix_provider_calls_idempotency_key"), "provider_calls", ["idempotency_key"]
    )
    op.execute(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON provider_transactions, provider_calls "
        f"TO {RUNTIME_ROLE}"
    )

    op.add_column("audit_events", sa.Column("chain_key", sa.String(40), nullable=True))
    op.add_column("audit_events", sa.Column("prev_hash", sa.String(64), nullable=True))
    op.add_column("audit_events", sa.Column("entry_hash", sa.String(64), nullable=True))
    op.execute(
        f"""
        CREATE FUNCTION opsledger_audit_hash(e audit_events) RETURNS text
        LANGUAGE sql STABLE SET search_path = {SEARCH_PATH} AS $$
            SELECT encode(sha256(convert_to(jsonb_build_array(
                e.prev_hash, e.id, e.chain_key, e.event_type, e.actor_type, e.actor_id,
                e.entity_type, e.entity_id, e.payload,
                to_char(e.occurred_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS.US')
            )::text, 'UTF8')), 'hex')
        $$;
        """
    )
    # Link the rows written before this revision.
    op.execute("ALTER TABLE audit_events DISABLE TRIGGER USER")
    op.execute(
        """
        DO $$
        DECLARE
            item audit_events;
            previous text;
        BEGIN
            FOR item IN SELECT * FROM audit_events ORDER BY sequence LOOP
                item.chain_key := coalesce(item.workspace_id::text, 'global');
                SELECT entry_hash INTO previous FROM audit_events
                    WHERE chain_key = item.chain_key ORDER BY sequence DESC LIMIT 1;
                item.prev_hash := coalesce(previous, repeat('0', 64));
                UPDATE audit_events SET chain_key = item.chain_key, prev_hash = item.prev_hash,
                    entry_hash = opsledger_audit_hash(item) WHERE id = item.id;
            END LOOP;
        END
        $$
        """
    )
    op.execute("ALTER TABLE audit_events ENABLE TRIGGER USER")
    op.execute(
        f"""
        CREATE FUNCTION opsledger_chain_audit() RETURNS trigger
        LANGUAGE plpgsql SET search_path = {SEARCH_PATH} AS $$
        DECLARE
            previous text;
        BEGIN
            NEW.chain_key := coalesce(NEW.workspace_id::text, 'global');
            PERFORM pg_advisory_xact_lock(hashtextextended(NEW.chain_key, 0));
            -- Numbered inside the lock, so sequence order is chain order.
            NEW.sequence := nextval(pg_get_serial_sequence('public.audit_events', 'sequence'));
            SELECT entry_hash INTO previous FROM audit_events
                WHERE chain_key = NEW.chain_key ORDER BY sequence DESC LIMIT 1;
            NEW.prev_hash := coalesce(previous, repeat('0', 64));
            NEW.entry_hash := opsledger_audit_hash(NEW);
            RETURN NEW;
        END
        $$;
        """
    )
    op.execute(
        "CREATE TRIGGER audit_events_chain BEFORE INSERT ON audit_events "
        "FOR EACH ROW EXECUTE FUNCTION opsledger_chain_audit()"
    )
    op.create_unique_constraint(
        op.f("uq_audit_events_chain_key_prev_hash"), "audit_events", ["chain_key", "prev_hash"]
    )


def downgrade() -> None:
    op.drop_constraint(op.f("uq_audit_events_chain_key_prev_hash"), "audit_events", type_="unique")
    op.execute("DROP TRIGGER audit_events_chain ON audit_events")
    op.execute("DROP FUNCTION opsledger_chain_audit()")
    op.execute("DROP FUNCTION opsledger_audit_hash(audit_events)")
    for column in ("entry_hash", "prev_hash", "chain_key"):
        op.drop_column("audit_events", column)
    op.drop_table("provider_calls")
    op.drop_table("provider_transactions")
