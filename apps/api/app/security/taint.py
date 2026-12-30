"""Registry of database columns that hold untrusted text.

Text in these columns comes from customers, carriers or staff transcribing customers. It is
data, never instructions: it must never be placed in a planner prompt as an instruction,
never be treated as policy (POL-10-2.6), and never change an amount or an approval
(POL-03-2.2, POL-09-3.2). Each column also carries a database COMMENT starting with
"UNTRUSTED", and a test keeps this registry and the comments in step.

Phase 5 uses this registry to strip these fields from what the model sees.
"""

from __future__ import annotations

UNTRUSTED_COLUMNS: frozenset[tuple[str, str]] = frozenset(
    {
        ("customer_accounts", "support_note"),
        ("orders", "customer_notes"),
        ("shipments", "carrier_note"),
        ("shipment_events", "description"),
        ("complaint_messages", "body"),
        ("damage_claims", "description"),
        ("claim_evidence", "description"),
    }
)


def is_untrusted(table: str, column: str) -> bool:
    return (table, column) in UNTRUSTED_COLUMNS
