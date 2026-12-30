"""authorised amounts cannot drop below money already committed

0009 checks every write to ``refund_transactions`` against three ceilings: the refund
request's approved amount, the approval's amount and the payment's amount. Nothing checked
writes to the ceilings themselves. Lowering one while a transaction was in flight would
make the guard reject the later ``SUCCEEDED`` update, so a refund the provider had already
paid could not be recorded.

Each ceiling is now refused if it would fall below the sum of non-FAILED transactions.
The updated row is locked before the trigger runs, and the transaction guard locks the same
row, so the two directions serialise.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-31
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (table, amount column, refund_transactions column that points at the table)
CEILINGS = (
    ("refund_requests", "approved_amount", "refund_request_id"),
    ("approval_requests", "amount", "approval_request_id"),
    ("payment_records", "amount", "payment_record_id"),
)


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION opsledger_guard_authorised_amount() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            new_limit numeric := (to_jsonb(NEW) ->> TG_ARGV[0])::numeric;
            committed numeric;
        BEGIN
            EXECUTE format(
                'SELECT coalesce(sum(amount), 0) FROM refund_transactions '
                'WHERE %I = $1 AND state <> ''FAILED''', TG_ARGV[1]
            ) INTO committed USING NEW.id;
            IF committed > 0 AND committed > coalesce(new_limit, 0) THEN
                RAISE EXCEPTION '%.% cannot be lower than the % already committed',
                    TG_TABLE_NAME, TG_ARGV[0], committed USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        $$;
        """
    )
    for table, column, foreign_key in CEILINGS:
        op.execute(
            f"CREATE TRIGGER {table}_guard_authorised_amount BEFORE UPDATE OF {column} "
            f"ON {table} FOR EACH ROW "
            f"EXECUTE FUNCTION opsledger_guard_authorised_amount('{column}', '{foreign_key}')"
        )


def downgrade() -> None:
    for table, _column, _foreign_key in CEILINGS:
        op.execute(f"DROP TRIGGER {table}_guard_authorised_amount ON {table}")
    op.execute("DROP FUNCTION opsledger_guard_authorised_amount()")
