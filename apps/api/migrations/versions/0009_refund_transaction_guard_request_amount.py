"""refund transaction guard also enforces the refund request's approved amount

0007 limited the transactions under one approval to that approval's amount, and the
transactions on one payment to the payment's amount. Nothing tied them to
``refund_requests.approved_amount``, the amount the rules engine authorised. A transaction
set can now never exceed that either, so the chain holds:

    executed <= approved (request) <= eligible <= original transaction amount

Locks are taken in a fixed order: refund request, approval, payment.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-31
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

GUARD_V2 = """
CREATE OR REPLACE FUNCTION opsledger_guard_refund_transaction() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    request_approved numeric;
    approval_status text;
    approval_amount numeric;
    payment_amount numeric;
    committed numeric;
BEGIN
    -- Lock order: refund request, approval, payment. Concurrent writers serialise here.
    SELECT approved_amount INTO request_approved
        FROM refund_requests WHERE id = NEW.refund_request_id FOR UPDATE;
    SELECT status, amount INTO approval_status, approval_amount
        FROM approval_requests WHERE id = NEW.approval_request_id FOR UPDATE;
    SELECT amount INTO payment_amount
        FROM payment_records WHERE id = NEW.payment_record_id FOR UPDATE;

    IF TG_OP = 'INSERT' AND approval_status NOT IN ('APPROVED', 'CONSUMED') THEN
        RAISE EXCEPTION 'refund transaction needs an APPROVED approval request, found %',
            approval_status USING ERRCODE = 'check_violation';
    END IF;

    IF NEW.state <> 'FAILED' THEN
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

GUARD_V1 = """
CREATE OR REPLACE FUNCTION opsledger_guard_refund_transaction() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    approval_status text;
    approval_amount numeric;
    payment_amount numeric;
    committed numeric;
BEGIN
    SELECT status, amount INTO approval_status, approval_amount
        FROM approval_requests WHERE id = NEW.approval_request_id FOR UPDATE;
    SELECT amount INTO payment_amount
        FROM payment_records WHERE id = NEW.payment_record_id FOR UPDATE;

    IF TG_OP = 'INSERT' AND approval_status NOT IN ('APPROVED', 'CONSUMED') THEN
        RAISE EXCEPTION 'refund transaction needs an APPROVED approval request, found %',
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
"""


def upgrade() -> None:
    op.execute(GUARD_V2)


def downgrade() -> None:
    op.execute(GUARD_V1)
