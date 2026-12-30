"""Generated documentation must match the code it documents."""

from __future__ import annotations

from app.db.schema_docs import OUTPUT, render


def test_schema_reference_is_up_to_date() -> None:
    assert OUTPUT.exists(), "run: uv run python -m app.db.schema_docs"
    committed = OUTPUT.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert committed == render(), "stale: run uv run python -m app.db.schema_docs"
