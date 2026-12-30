"""separate migration and runtime database privileges

Revision ID: 0011
Revises: 0010
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA public TO opsledger_app")
    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA public TO opsledger_app")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO opsledger_app")
    op.execute(
        """
        DO $$
        DECLARE
            item record;
        BEGIN
            FOR item IN
                SELECT tablename
                  FROM pg_tables
                 WHERE schemaname = 'public'
                   AND tablename <> 'alembic_version'
            LOOP
                EXECUTE format(
                    'GRANT INSERT ON TABLE public.%I TO opsledger_app', item.tablename
                );
                IF item.tablename NOT IN ('audit_events', 'security_events') THEN
                    EXECUTE format(
                        'GRANT UPDATE, DELETE ON TABLE public.%I TO opsledger_app',
                        item.tablename
                    );
                END IF;
            END LOOP;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM opsledger_app")
    op.execute("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM opsledger_app")
    op.execute("REVOKE USAGE ON SCHEMA public FROM opsledger_app")
