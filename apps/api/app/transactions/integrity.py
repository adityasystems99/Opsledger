"""Check one workspace's money records and audit chain against each other."""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

_CHECKS = {
    "ledger journals balance": """
        SELECT journal_id::text FROM financial_ledger_entries WHERE workspace_id = :w
        GROUP BY journal_id
        HAVING sum(CASE direction WHEN 'DEBIT' THEN amount ELSE -amount END) <> 0""",
    "executed amount equals succeeded transactions": """
        SELECT r.request_number FROM refund_requests r
        LEFT JOIN refund_transactions t ON t.refund_request_id = r.id AND t.state = 'SUCCEEDED'
        WHERE r.workspace_id = :w GROUP BY r.id
        HAVING r.executed_amount <> coalesce(sum(t.amount), 0)""",
    "refunds never exceed the payment": """
        SELECT p.payment_reference FROM payment_records p
        JOIN orders o ON o.id = p.order_id
        JOIN refund_transactions t ON t.payment_record_id = p.id AND t.state <> 'FAILED'
        WHERE o.workspace_id = :w GROUP BY p.id HAVING sum(t.amount) > p.amount""",
    "every succeeded refund is in the ledger": """
        SELECT t.idempotency_key FROM refund_transactions t JOIN orders o ON o.id = t.order_id
        WHERE o.workspace_id = :w AND t.state = 'SUCCEEDED' AND NOT EXISTS (
            SELECT 1 FROM financial_ledger_entries l WHERE l.refund_transaction_id = t.id)""",
    "the provider agrees": """
        SELECT p.idempotency_key FROM provider_transactions p
        LEFT JOIN refund_transactions t ON t.idempotency_key = p.idempotency_key
        WHERE p.workspace_id = :w AND p.operation = 'REFUND'
          AND (t.id IS NULL OR t.amount <> p.amount OR t.state = 'FAILED')""",
    "audit chain is intact": """
        SELECT a.sequence::text FROM audit_events a
        WHERE a.chain_key = :chain AND (
            a.entry_hash IS DISTINCT FROM opsledger_audit_hash(a)
            OR a.prev_hash IS DISTINCT FROM coalesce(
                (SELECT b.entry_hash FROM audit_events b
                 WHERE b.chain_key = a.chain_key AND b.sequence < a.sequence
                 ORDER BY b.sequence DESC LIMIT 1), repeat('0', 64)))""",
}


def verify(session: Session, workspace_id: uuid.UUID) -> dict[str, list[str]]:
    """Each check's name and the records that break it (empty when it holds)."""
    params = {"w": workspace_id, "chain": str(workspace_id)}
    return {
        name: [str(row) for row in session.execute(text(sql), params).scalars().all()]
        for name, sql in _CHECKS.items()
    }
