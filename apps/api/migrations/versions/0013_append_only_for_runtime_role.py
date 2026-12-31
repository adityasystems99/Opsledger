"""append-only tables are closed to the runtime role

0011 withheld UPDATE and DELETE on ``audit_events`` and ``security_events`` only. The other
append-only tables, the money ledger among them, were still writable by ``opsledger_app``,
and since any role may set ``opsledger.allow_purge``, it could delete their rows.

Two layers now:

- the runtime role holds no UPDATE or DELETE privilege on any append-only table;
- the purge setting is honoured only when the *login* role is a member of the table's owner.
  A cascading delete runs with the owner's rights, so checking the current role would let a
  runtime session purge a workspace; ``session_user`` does not change.

Purging a workspace (``seed --reset``) therefore needs the migration URL.

Revision ID: 0013
Revises: 0012
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RUNTIME_ROLE = "opsledger_app"

# Every table with an opsledger_forbid_mutation trigger (created in 0007).
APPEND_ONLY_TABLES = (
    "shipment_events",
    "complaint_messages",
    "claim_assessments",
    "approval_events",
    "transaction_events",
    "financial_ledger_entries",
    "security_events",
    "audit_events",
    "policy_documents",
    "policy_versions",
    "policy_clauses",
    "policy_relationships",
)
# What 0011 had already withheld, so downgrading gives back only the rest.
WITHHELD_BY_0011 = ("audit_events", "security_events")

FORBID_MUTATION = """
CREATE OR REPLACE FUNCTION opsledger_forbid_mutation() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
    IF opsledger_purge_allowed(TG_RELID) THEN
        -- Workspace purge may detach an audit event, never alter its payload.
        IF TG_OP = 'UPDATE' AND TG_TABLE_NAME = 'audit_events' THEN
            IF OLD.workspace_id IS NOT NULL AND NEW.workspace_id IS NULL
               AND (to_jsonb(NEW) - 'workspace_id') = (to_jsonb(OLD) - 'workspace_id') THEN
                RETURN NEW;
            END IF;
        ELSIF TG_OP = 'DELETE' THEN
            RETURN OLD;
        ELSIF TG_OP = 'TRUNCATE' THEN
            RETURN NULL;
        END IF;
    END IF;
    RAISE EXCEPTION 'table % is append-only: % is not allowed', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'restrict_violation';
END
$$;
"""

FORBID_MUTATION_0012 = """
CREATE OR REPLACE FUNCTION opsledger_forbid_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND TG_TABLE_NAME = 'audit_events' THEN
        IF coalesce(current_setting('opsledger.allow_purge', true), '') = 'on'
           AND OLD.workspace_id IS NOT NULL
           AND NEW.workspace_id IS NULL
           AND (to_jsonb(NEW) - 'workspace_id') =
               (to_jsonb(OLD) - 'workspace_id') THEN
            RETURN NEW;
        END IF;
    END IF;
    IF TG_OP IN ('DELETE', 'TRUNCATE')
       AND coalesce(current_setting('opsledger.allow_purge', true), '') = 'on' THEN
        IF TG_OP = 'DELETE' THEN
            RETURN OLD;
        END IF;
        RETURN NULL;
    END IF;
    RAISE EXCEPTION 'table % is append-only: % is not allowed', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'restrict_violation';
END
$$;
"""


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION opsledger_purge_allowed(target oid) RETURNS boolean
        LANGUAGE sql STABLE SET search_path = pg_catalog, public, pg_temp AS $$
            SELECT coalesce(current_setting('opsledger.allow_purge', true), '') = 'on'
               AND pg_has_role(
                       session_user, (SELECT relowner FROM pg_class WHERE oid = target), 'MEMBER'
                   )
        $$;
        """
    )
    op.execute(FORBID_MUTATION)
    op.execute(f"REVOKE UPDATE, DELETE ON {', '.join(APPEND_ONLY_TABLES)} FROM {RUNTIME_ROLE}")


def downgrade() -> None:
    restored = [t for t in APPEND_ONLY_TABLES if t not in WITHHELD_BY_0011]
    op.execute(f"GRANT UPDATE, DELETE ON {', '.join(restored)} TO {RUNTIME_ROLE}")
    op.execute(FORBID_MUTATION_0012)
    op.execute("DROP FUNCTION opsledger_purge_allowed(oid)")
