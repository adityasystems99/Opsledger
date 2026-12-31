"""Generate docs/schema-reference.md from the ORM models.

    uv run python -m app.db.schema_docs

A test compares the committed file with the generator's output, so the document cannot
silently drift from the models (and the models are checked against the migrations).
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import CheckConstraint, Index, Table, UniqueConstraint
from sqlalchemy.dialects import postgresql

import app.db.models  # noqa: F401  (registers every table)
from app.db.base import Base

OUTPUT = Path(__file__).resolve().parents[4] / "docs" / "schema-reference.md"

DOMAINS: dict[str, tuple[str, ...]] = {
    "Customer and account": (
        "workspaces", "account_tiers", "customers", "customer_accounts", "addresses",
    ),
    "Order": (
        "orders", "order_items", "shipments", "shipment_events", "product_snapshots",
    ),
    "Refund and financial": (
        "payment_records", "refund_requests", "refund_items", "refund_transactions",
        "financial_ledger_entries", "idempotency_records", "provider_transactions",
        "provider_calls",
    ),
    "Complaint and evidence": (
        "complaint_cases", "complaint_messages", "damage_claims", "claim_evidence",
        "claim_assessments",
    ),
    "Policy": (
        "policy_documents", "policy_versions", "policy_clauses", "policy_relationships",
        "policy_retrieval_metadata",
    ),
    "Security and audit": (
        "approval_requests", "approval_events", "security_events", "audit_events",
        "transaction_events",
    ),
    "Agent and observability": (
        "conversation_sessions", "agent_traces", "agent_tool_events", "evaluation_runs",
        "evaluation_results",
    ),
}  # fmt: skip


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _predicate(index: Index) -> str:
    """The WHERE clause of a partial index, or an empty string."""
    where = index.dialect_options["postgresql"].get("where")
    return "" if where is None else str(where)


def _relationships(tables: tuple[str, ...]) -> list[str]:
    """Mermaid edges for foreign keys leaving these tables (workspace ownership omitted)."""
    edges = []
    for name in tables:
        table = Base.metadata.tables[name]
        for fk in sorted(table.foreign_key_constraints, key=lambda c: str(c.name)):
            parent = fk.referred_table.name
            columns = [c.name for c in fk.columns]
            if parent == "workspaces":
                continue
            child_columns = [c for c in fk.columns if c.name != "workspace_id"]
            optional = any(c.nullable for c in child_columns)
            one = "|o" if optional else "||"
            label = ", ".join(c for c in columns if c != "workspace_id")
            edges.append(f'  {parent.upper()} {one}--o{{ {name.upper()} : "{label}"')
    return edges


def _table_section(table: Table) -> list[str]:
    dialect = postgresql.dialect()  # type: ignore[no-untyped-call]
    lines = [f"### `{table.name}`", ""]
    if table.comment:
        lines += [table.comment, ""]
    lines += ["| Column | Type | Null | Notes |", "|---|---|---|---|"]
    for column in table.columns:
        notes = []
        if column.primary_key:
            notes.append("primary key")
        notes += sorted(f"references `{fk.target_fullname}`" for fk in column.foreign_keys)
        if column.comment:
            notes.append(column.comment)
        kind = str(column.type.compile(dialect=dialect)).replace(
            "TIMESTAMP WITH TIME ZONE", "TIMESTAMPTZ"
        )
        null = "yes" if column.nullable else "no"
        lines.append(f"| `{column.name}` | {kind} | {null} | {_cell('; '.join(notes))} |")
    uniques = [
        ", ".join(c.name for c in u.columns)
        for u in table.constraints
        if isinstance(u, UniqueConstraint)
    ]
    checks = sorted(
        (str(c.name), str(c.sqltext)) for c in table.constraints if isinstance(c, CheckConstraint)
    )
    indexes = sorted(
        (
            str(i.name),
            ", ".join(c.name for c in i.columns),
            bool(i.unique),
            _predicate(i),
        )
        for i in table.indexes
    )
    if uniques:
        lines += ["", "Unique: " + "; ".join(f"({u})" for u in sorted(set(uniques)))]
    if checks:
        lines += ["", "Checks:", ""]
        lines += [f"- `{name}`: `{' '.join(sql.split())}`" for name, sql in checks]
    if indexes:
        lines += ["", "Indexes:", ""]
        for name, columns, unique, where in indexes:
            extra = (" unique" if unique else "") + (f" where {where}" if where else "")
            lines.append(f"- `{name}` on ({columns}){extra}")
    lines.append("")
    return lines


def render() -> str:
    documented = {t for tables in DOMAINS.values() for t in tables}
    if documented != set(Base.metadata.tables):
        raise RuntimeError(f"DOMAINS is out of date: {documented ^ set(Base.metadata.tables)}")
    lines = [
        "# Schema reference",
        "",
        "Generated by `python -m app.db.schema_docs` from the SQLAlchemy models. Do not edit.",
        "Design rationale is in [database-schema.md](database-schema.md). Triggers and the",
        "`policy_clause_metadata` view are defined in migrations 0007 and 0009.",
        "",
        "## ER diagrams",
        "",
        "One diagram per domain, showing foreign keys that leave the domain's tables.",
        "`WORKSPACES` ownership is left out: most customer-data tables carry `workspace_id`.",
        "",
    ]
    for domain, tables in DOMAINS.items():
        edges = _relationships(tables)
        if not edges:
            continue
        lines += [f"### {domain}", "", "```mermaid", "erDiagram", *edges, "```", ""]
    lines += ["## Tables", ""]
    for domain, tables in DOMAINS.items():
        lines += [f"## {domain} domain", ""]
        for name in tables:
            lines += _table_section(Base.metadata.tables[name])
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    OUTPUT.write_text(render(), encoding="utf-8", newline="\n")
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    main()
