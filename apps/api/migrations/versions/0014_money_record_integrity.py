"""recorded money cannot be rewritten

Closes ways of refunding the same money twice, or of recording money that did not move,
that 0007 to 0010 accepted:

- a refund transaction's identity and amount are fixed, a SUCCEEDED one is final, and rows
  are deleted only by an owner purge;
- NaN, which compares greater than every number, is refused in every money column;
- a live transaction needs a CAPTURED payment (the request's own) and an APPROVED approval,
  and neither can be withdrawn while the transaction stands;
- a request's original amount is its payment's amount and never changes;
- a ledger posting for a refund matches a SUCCEEDED transaction, once, on the same order;
- a refund line cannot exceed its order line;
- guards refuse REPEATABLE READ, where they cannot see concurrently committed refunds;
- every guard function pins ``search_path``, so a temporary table cannot stand in for the
  table it sums.

Revision ID: 0014
Revises: 0013
"""

import runpy
from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SEARCH_PATH = "pg_catalog, public, pg_temp"

MONEY_COLUMNS = {
    "account_tiers": ("min_trailing_year_spend",),
    "product_snapshots": ("list_price",),
    "orders": (
        "subtotal_amount",
        "discount_amount",
        "shipping_amount",
        "tax_amount",
        "total_amount",
    ),
    "payment_records": ("amount",),
    "order_items": ("unit_price", "discount_amount", "tax_amount", "line_total"),
    "refund_requests": (
        "original_transaction_amount",
        "requested_amount",
        "eligible_amount",
        "approved_amount",
        "executed_amount",
    ),
    "approval_requests": ("amount",),
    "refund_items": ("requested_amount", "eligible_amount", "approved_amount"),
    "refund_transactions": ("amount",),
    "financial_ledger_entries": ("amount",),
}

GUARD_TRANSACTION = f"""
CREATE OR REPLACE FUNCTION opsledger_guard_refund_transaction() RETURNS trigger
LANGUAGE plpgsql SET search_path = {SEARCH_PATH} AS $$
DECLARE
    request_approved numeric;
    approval_status text;
    approval_amount numeric;
    payment_status text;
    payment_amount numeric;
    committed numeric;
    reviving boolean := false;
BEGIN
    PERFORM opsledger_refuse_repeatable_read();
    IF TG_OP = 'UPDATE' THEN
        reviving := OLD.state = 'FAILED' AND NEW.state <> 'FAILED';
    END IF;

    -- Lock order: refund request, approval, payment. Concurrent writers serialise here.
    SELECT approved_amount INTO request_approved
        FROM refund_requests WHERE id = NEW.refund_request_id FOR UPDATE;
    SELECT status, amount INTO approval_status, approval_amount
        FROM approval_requests WHERE id = NEW.approval_request_id FOR UPDATE;
    SELECT status, amount INTO payment_status, payment_amount
        FROM payment_records WHERE id = NEW.payment_record_id FOR UPDATE;

    IF (TG_OP = 'INSERT' OR reviving) AND approval_status NOT IN ('APPROVED', 'CONSUMED') THEN
        RAISE EXCEPTION 'refund transaction needs an APPROVED approval request, found %',
            approval_status USING ERRCODE = 'check_violation';
    END IF;

    IF NEW.state <> 'FAILED' THEN
        -- Only when money is first committed: an in-flight refund must stay recordable.
        IF (TG_OP = 'INSERT' OR reviving) AND payment_status <> 'CAPTURED' THEN
            RAISE EXCEPTION 'refund transaction needs a captured payment, found %',
                payment_status USING ERRCODE = 'check_violation';
        END IF;
        IF request_approved IS NULL THEN
            RAISE EXCEPTION 'refund request has no approved amount'
                USING ERRCODE = 'check_violation';
        END IF;

        SELECT coalesce(sum(amount), 0) INTO committed FROM refund_transactions
            WHERE refund_request_id = NEW.refund_request_id
              AND state <> 'FAILED' AND id <> NEW.id;
        IF committed + NEW.amount > request_approved THEN
            RAISE EXCEPTION 'refund transactions would exceed the request approved amount'
                USING ERRCODE = 'check_violation';
        END IF;

        SELECT coalesce(sum(amount), 0) INTO committed FROM refund_transactions
            WHERE approval_request_id = NEW.approval_request_id
              AND state <> 'FAILED' AND id <> NEW.id;
        IF committed + NEW.amount > approval_amount THEN
            RAISE EXCEPTION 'refund transactions would exceed the approved amount'
                USING ERRCODE = 'check_violation';
        END IF;

        SELECT coalesce(sum(amount), 0) INTO committed FROM refund_transactions
            WHERE payment_record_id = NEW.payment_record_id
              AND state <> 'FAILED' AND id <> NEW.id;
        IF committed + NEW.amount > payment_amount THEN
            RAISE EXCEPTION 'refund transactions would exceed the payment amount'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END
$$;
"""

GUARD_AUTHORISED = f"""
CREATE OR REPLACE FUNCTION opsledger_guard_authorised_amount() RETURNS trigger
LANGUAGE plpgsql SET search_path = {SEARCH_PATH} AS $$
DECLARE
    new_limit numeric := (to_jsonb(NEW) ->> TG_ARGV[0])::numeric;
    committed numeric;
BEGIN
    PERFORM opsledger_refuse_repeatable_read();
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

# (function, trigger, table, event, body)
NEW_GUARDS = (
    (
        "opsledger_fix_refund_transaction",
        # Sorts before refund_transactions_guard, so it reports first.
        "refund_transactions_fixed",
        "refund_transactions",
        "BEFORE UPDATE OR DELETE",
        """
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF opsledger_purge_allowed(TG_RELID) THEN
                    RETURN OLD;
                END IF;
                RAISE EXCEPTION 'refund transactions cannot be deleted'
                    USING ERRCODE = 'restrict_violation';
            END IF;
            IF (NEW.id, NEW.refund_request_id, NEW.approval_request_id, NEW.order_id,
                NEW.payment_record_id, NEW.idempotency_key, NEW.provider, NEW.amount,
                NEW.currency)
               IS DISTINCT FROM
               (OLD.id, OLD.refund_request_id, OLD.approval_request_id, OLD.order_id,
                OLD.payment_record_id, OLD.idempotency_key, OLD.provider, OLD.amount,
                OLD.currency) THEN
                RAISE EXCEPTION 'refund transaction fields are fixed once recorded'
                    USING ERRCODE = 'restrict_violation';
            END IF;
            IF OLD.state = 'SUCCEEDED'
               AND (NEW.state, NEW.provider_reference, NEW.completed_at)
                   IS DISTINCT FROM (OLD.state, OLD.provider_reference, OLD.completed_at) THEN
                RAISE EXCEPTION 'a succeeded refund is final'
                    USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
        END
        """,
    ),
    (
        "opsledger_keep_payment_captured",
        "payment_records_keep_captured",
        "payment_records",
        "BEFORE UPDATE OF status",
        """
        BEGIN
            IF NEW.status <> 'CAPTURED' AND EXISTS (
                SELECT 1 FROM refund_transactions
                WHERE payment_record_id = NEW.id AND state <> 'FAILED'
            ) THEN
                RAISE EXCEPTION 'payment has live refund transactions and must stay CAPTURED'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        """,
    ),
    (
        "opsledger_keep_approval",
        "approval_requests_keep_approved",
        "approval_requests",
        "BEFORE UPDATE OF status",
        """
        BEGIN
            IF NEW.status NOT IN ('APPROVED', 'CONSUMED') AND EXISTS (
                SELECT 1 FROM refund_transactions
                WHERE approval_request_id = NEW.id AND state <> 'FAILED'
            ) THEN
                RAISE EXCEPTION 'approval has live refund transactions and cannot become %',
                    NEW.status USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        """,
    ),
    (
        "opsledger_check_original_amount",
        "refund_requests_original_amount",
        "refund_requests",
        "BEFORE INSERT OR UPDATE OF original_transaction_amount, payment_record_id",
        """
        DECLARE
            paid numeric;
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                IF NEW.original_transaction_amount = OLD.original_transaction_amount
                   AND NEW.payment_record_id = OLD.payment_record_id THEN
                    RETURN NEW;
                END IF;
                IF NEW.original_transaction_amount <> OLD.original_transaction_amount THEN
                    RAISE EXCEPTION 'original transaction amount is a snapshot and never changes'
                        USING ERRCODE = 'check_violation';
                END IF;
            END IF;
            -- A payment of another order is the foreign key's business, not this one's.
            SELECT amount INTO paid FROM payment_records
                WHERE id = NEW.payment_record_id AND order_id = NEW.order_id;
            IF paid IS NOT NULL AND NEW.original_transaction_amount <> paid THEN
                RAISE EXCEPTION 'original transaction amount must equal the payment amount'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        """,
    ),
    (
        "opsledger_check_refund_item",
        "refund_items_within_order_line",
        "refund_items",
        "BEFORE INSERT OR UPDATE",
        """
        DECLARE
            line record;
        BEGIN
            SELECT quantity, line_total INTO line FROM order_items WHERE id = NEW.order_item_id;
            IF NEW.quantity_requested > line.quantity
               OR NEW.requested_amount > line.line_total
               OR NEW.eligible_amount > line.line_total
               OR NEW.approved_amount > line.line_total THEN
                RAISE EXCEPTION 'refund item exceeds the order line'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        """,
    ),
    (
        "opsledger_check_refund_posting",
        "financial_ledger_entries_match_refund",
        "financial_ledger_entries",
        "BEFORE INSERT",
        """
        BEGIN
            IF NEW.refund_transaction_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM refund_transactions
                WHERE id = NEW.refund_transaction_id AND state = 'SUCCEEDED'
                  AND amount = NEW.amount
            ) THEN
                RAISE EXCEPTION 'ledger entry must match a SUCCEEDED refund of the same amount'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        """,
    ),
)

UNPINNED_BEFORE = (
    "opsledger_derive_executed_amount()",
    "opsledger_refresh_executed_amount()",
    "opsledger_check_journal_balance()",
)


def upgrade() -> None:
    op.execute(
        f"""
        CREATE FUNCTION opsledger_refuse_repeatable_read() RETURNS void
        LANGUAGE plpgsql SET search_path = {SEARCH_PATH} AS $$
        BEGIN
            IF current_setting('transaction_isolation') = 'repeatable read' THEN
                RAISE EXCEPTION 'money guards need READ COMMITTED or SERIALIZABLE, '
                    'not REPEATABLE READ' USING ERRCODE = 'feature_not_supported';
            END IF;
        END
        $$;
        """
    )
    for function in UNPINNED_BEFORE:
        op.execute(f"ALTER FUNCTION {function} SET search_path = {SEARCH_PATH}")
    op.execute(GUARD_TRANSACTION)
    op.execute(GUARD_AUTHORISED)
    for function, trigger, table, event, body in NEW_GUARDS:
        op.execute(
            f"CREATE FUNCTION {function}() RETURNS trigger LANGUAGE plpgsql "
            f"SET search_path = {SEARCH_PATH} AS $${body}$$"
        )
        op.execute(
            f"CREATE TRIGGER {trigger} {event} ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION {function}()"
        )

    for table, columns in MONEY_COLUMNS.items():
        for column in columns:
            op.create_check_constraint(
                op.f(f"ck_{table}_{column}_not_nan"), table, f"{column} <> 'NaN'"
            )

    op.create_unique_constraint(
        op.f("uq_refund_requests_id_payment_record_id"),
        "refund_requests",
        ["id", "payment_record_id"],
    )
    op.create_foreign_key(
        "fk_refund_transactions_request_payment",
        "refund_transactions",
        "refund_requests",
        ["refund_request_id", "payment_record_id"],
        ["id", "payment_record_id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        op.f("uq_refund_transactions_id_order_id"), "refund_transactions", ["id", "order_id"]
    )
    op.create_foreign_key(
        "fk_ledger_refund_order",
        "financial_ledger_entries",
        "refund_transactions",
        ["refund_transaction_id", "order_id"],
        ["id", "order_id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_ledger_payment_order",
        "financial_ledger_entries",
        "payment_records",
        ["payment_record_id", "order_id"],
        ["id", "order_id"],
        ondelete="CASCADE",
    )
    op.create_index(
        "uq_ledger_one_posting_per_refund",
        "financial_ledger_entries",
        ["refund_transaction_id", "entry_type", "account_code", "direction"],
        unique=True,
        postgresql_where="refund_transaction_id IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_index("uq_ledger_one_posting_per_refund", table_name="financial_ledger_entries")
    for name, table in (
        ("fk_ledger_payment_order", "financial_ledger_entries"),
        ("fk_ledger_refund_order", "financial_ledger_entries"),
    ):
        op.drop_constraint(name, table, type_="foreignkey")
    op.drop_constraint(
        op.f("uq_refund_transactions_id_order_id"), "refund_transactions", type_="unique"
    )
    op.drop_constraint(
        "fk_refund_transactions_request_payment", "refund_transactions", type_="foreignkey"
    )
    op.drop_constraint(
        op.f("uq_refund_requests_id_payment_record_id"), "refund_requests", type_="unique"
    )
    for table, columns in MONEY_COLUMNS.items():
        for column in columns:
            op.drop_constraint(op.f(f"ck_{table}_{column}_not_nan"), table, type_="check")
    for function, trigger, table, _event, _body in NEW_GUARDS:
        op.execute(f"DROP TRIGGER {trigger} ON {table}")
        op.execute(f"DROP FUNCTION {function}()")
    op.execute(_previous("0009_refund_transaction_guard_request_amount", "GUARD_V2"))
    op.execute(_previous("0010_guard_authorised_amounts", None))
    for function in UNPINNED_BEFORE:
        op.execute(f"ALTER FUNCTION {function} RESET search_path")
    op.execute("DROP FUNCTION opsledger_refuse_repeatable_read()")


def _previous(revision_module: str, constant: str | None) -> str:
    """The function body this revision replaced, so that downgrading restores it exactly."""
    if constant is not None:
        path = Path(__file__).with_name(f"{revision_module}.py")
        return str(runpy.run_path(str(path))[constant])
    return """
        CREATE OR REPLACE FUNCTION opsledger_guard_authorised_amount() RETURNS trigger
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
