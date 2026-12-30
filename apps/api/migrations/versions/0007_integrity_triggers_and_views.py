"""integrity triggers and views

Database-level guards that the ORM cannot express:

1. Append-only tables: UPDATE is always rejected; DELETE and TRUNCATE are rejected unless
   the transaction has set ``opsledger.allow_purge = 'on'`` (used only to delete a whole
   demo workspace). This prevents accidents, not a malicious database user: Phase 4
   revokes UPDATE and DELETE from the application role.
2. ``refund_requests.executed_amount`` is derived: always the sum of SUCCEEDED refund
   transactions, recomputed by trigger, so it cannot be set by hand.
3. A refund transaction must reference an APPROVED (or CONSUMED) approval, and the
   non-failed transactions under one approval or one payment can never exceed that
   approval's or payment's amount. The approval and payment rows are locked, so two
   concurrent inserts cannot both pass.
4. Each ledger journal must balance (debits = credits), checked at commit.
5. ``policy_clause_metadata`` view: every clause with the metadata fields from the Phase 1
   brief, including ``supersedes``.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-31
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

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


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION opsledger_forbid_mutation() RETURNS trigger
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
    for table in APPEND_ONLY_TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION opsledger_forbid_mutation()"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION opsledger_forbid_mutation()"
        )
        op.execute(f"COMMENT ON TABLE {table} IS 'Append-only: UPDATE and DELETE are blocked'")

    # 2. executed_amount is derived from SUCCEEDED transactions.
    op.execute(
        """
        CREATE FUNCTION opsledger_derive_executed_amount() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.executed_amount := (
                SELECT coalesce(sum(amount), 0) FROM refund_transactions
                WHERE refund_request_id = NEW.id AND state = 'SUCCEEDED'
            );
            RETURN NEW;
        END
        $$;
        CREATE TRIGGER refund_requests_derive_executed_amount
            BEFORE INSERT OR UPDATE ON refund_requests
            FOR EACH ROW EXECUTE FUNCTION opsledger_derive_executed_amount();

        CREATE FUNCTION opsledger_refresh_executed_amount() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            target uuid;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                target := OLD.refund_request_id;
            ELSE
                target := NEW.refund_request_id;
            END IF;
            -- The BEFORE UPDATE trigger above recomputes the value; the CHECK constraint
            -- executed_within_approved then rejects any over-execution.
            UPDATE refund_requests SET updated_at = now() WHERE id = target;
            RETURN NULL;
        END
        $$;
        CREATE TRIGGER refund_transactions_refresh_executed_amount
            AFTER INSERT OR DELETE OR UPDATE OF state, amount ON refund_transactions
            FOR EACH ROW EXECUTE FUNCTION opsledger_refresh_executed_amount();
        """
    )

    # 3. Approval and amount guard on refund transactions.
    op.execute(
        """
        CREATE FUNCTION opsledger_guard_refund_transaction() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            approval_status text;
            approval_amount numeric;
            payment_amount numeric;
            committed numeric;
        BEGIN
            -- Lock order: approval, then payment. Concurrent writers serialise here.
            SELECT status, amount INTO approval_status, approval_amount
                FROM approval_requests WHERE id = NEW.approval_request_id FOR UPDATE;
            SELECT amount INTO payment_amount
                FROM payment_records WHERE id = NEW.payment_record_id FOR UPDATE;

            IF TG_OP = 'INSERT' AND approval_status NOT IN ('APPROVED', 'CONSUMED') THEN
                RAISE EXCEPTION
                    'refund transaction needs an APPROVED approval request, found %',
                    approval_status USING ERRCODE = 'check_violation';
            END IF;

            IF NEW.state <> 'FAILED' THEN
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
        CREATE TRIGGER refund_transactions_guard
            BEFORE INSERT OR UPDATE OF amount, state, approval_request_id, payment_record_id
            ON refund_transactions
            FOR EACH ROW EXECUTE FUNCTION opsledger_guard_refund_transaction();
        """
    )

    # 4. Balanced journals, checked at commit so all entries of a journal can be inserted.
    op.execute(
        """
        CREATE FUNCTION opsledger_check_journal_balance() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            balance numeric;
            currencies integer;
        BEGIN
            SELECT coalesce(sum(CASE direction WHEN 'DEBIT' THEN amount ELSE -amount END), 0),
                   count(DISTINCT currency)
                INTO balance, currencies
                FROM financial_ledger_entries WHERE journal_id = NEW.journal_id;
            IF balance <> 0 OR currencies <> 1 THEN
                RAISE EXCEPTION 'ledger journal % does not balance (difference %)',
                    NEW.journal_id, balance USING ERRCODE = 'check_violation';
            END IF;
            RETURN NULL;
        END
        $$;
        CREATE CONSTRAINT TRIGGER financial_ledger_entries_balanced
            AFTER INSERT ON financial_ledger_entries
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION opsledger_check_journal_balance();
        """
    )

    # 5. Clause metadata as listed in the Phase 1 brief.
    op.execute(
        """
        CREATE VIEW policy_clause_metadata AS
        SELECT
            d.document_id,
            c.clause_id,
            v.version_number AS version,
            v.version_label,
            v.version_kind,
            c.section,
            c.heading,
            c.effective_from,
            c.effective_to,
            c.recorded_at,
            coalesce(
                (SELECT array_agg(t.clause_id ORDER BY t.clause_id)
                   FROM policy_relationships r
                   JOIN policy_clauses t ON t.id = r.target_clause_id
                  WHERE r.source_clause_id = c.id AND r.relationship_type = 'SUPERSEDES'),
                '{}'::varchar[]
            ) AS supersedes,
            c.priority,
            c.region,
            c.applicable_account_tier,
            c.product_category,
            c.refund_reason,
            c.parameters,
            c.content
        FROM policy_clauses c
        JOIN policy_versions v ON v.id = c.policy_version_id
        JOIN policy_documents d ON d.id = c.policy_document_id;
        """
    )


def downgrade() -> None:
    op.execute("DROP VIEW policy_clause_metadata")
    op.execute("DROP TRIGGER financial_ledger_entries_balanced ON financial_ledger_entries")
    op.execute("DROP FUNCTION opsledger_check_journal_balance()")
    op.execute("DROP TRIGGER refund_transactions_guard ON refund_transactions")
    op.execute("DROP FUNCTION opsledger_guard_refund_transaction()")
    op.execute("DROP TRIGGER refund_transactions_refresh_executed_amount ON refund_transactions")
    op.execute("DROP FUNCTION opsledger_refresh_executed_amount()")
    op.execute("DROP TRIGGER refund_requests_derive_executed_amount ON refund_requests")
    op.execute("DROP FUNCTION opsledger_derive_executed_amount()")
    for table in APPEND_ONLY_TABLES:
        op.execute(f"COMMENT ON TABLE {table} IS NULL")
        op.execute(f"DROP TRIGGER {table}_no_truncate ON {table}")
        op.execute(f"DROP TRIGGER {table}_append_only ON {table}")
    op.execute("DROP FUNCTION opsledger_forbid_mutation()")
