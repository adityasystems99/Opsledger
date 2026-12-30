"""Deterministic identifiers for seed data and the policy corpus.

The same input always yields the same UUID, so seeding and ingestion are reproducible and
repeat runs find the rows they wrote before instead of creating duplicates.
"""

from __future__ import annotations

import uuid

# Fixed namespace for this project. The .invalid TLD guarantees it never names a real site.
OPSLEDGER_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://opsledger.invalid/ids")


def stable_id(kind: str, *parts: object) -> uuid.UUID:
    key = "/".join([kind, *(str(p) for p in parts)])
    return uuid.uuid5(OPSLEDGER_NAMESPACE, key)
