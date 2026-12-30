"""preserve audit records when a workspace is purged

Revision ID: 0012
Revises: 0011
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION opsledger_forbid_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND TG_TABLE_NAME = 'audit_events' THEN
                -- Workspace purge may detach an event, never alter its audit payload.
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
    )
    op.drop_constraint(
        "fk_audit_events_workspace_id_workspaces", "audit_events", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_audit_events_workspace_id_workspaces",
        "audit_events",
        "workspaces",
        ["workspace_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint(
        "fk_security_events_workspace_id_workspaces", "security_events", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_security_events_workspace_id_workspaces",
        "security_events",
        "workspaces",
        ["workspace_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_security_events_workspace_id_workspaces", "security_events", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_security_events_workspace_id_workspaces",
        "security_events",
        "workspaces",
        ["workspace_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(
        "fk_audit_events_workspace_id_workspaces", "audit_events", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_audit_events_workspace_id_workspaces",
        "audit_events",
        "workspaces",
        ["workspace_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION opsledger_forbid_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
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
    )
