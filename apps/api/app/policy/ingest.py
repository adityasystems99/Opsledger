"""Load the policy corpus into PostgreSQL without ever rewriting history.

Ingestion is idempotent: unchanged documents are a no-op. A clause, version or document that
already exists with different content, metadata or relationships, or that is missing from the
files, is refused with ``PolicyHistoryError``, because policy history must stay auditable. To
change a rule, publish a new version whose clauses SUPERSEDE the old ones (see POL-01
Addendum A).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.db.base import utcnow
from app.db.models import (
    AuditEvent,
    PolicyClause,
    PolicyDocument,
    PolicyRelationship,
    PolicyVersion,
)
from app.domain.enums import ActorType, ConflictResolution, PolicyRelationshipType
from app.domain.ids import stable_id
from app.policy.corpus import ClauseSource, ConflictDecl, DocumentSource, VersionSource


class PolicyHistoryError(RuntimeError):
    """Ingestion would overwrite recorded policy history."""


@dataclass
class IngestReport:
    documents_created: int = 0
    versions_created: int = 0
    clauses_created: int = 0
    relationships_created: int = 0
    unchanged_clauses: int = 0
    created_clause_ids: list[str] = field(default_factory=list)


def _compare(kind: str, key: str, existing: dict[str, Any], incoming: dict[str, Any]) -> None:
    diffs = sorted(k for k in incoming if existing.get(k) != incoming[k])
    if diffs:
        raise PolicyHistoryError(
            f"{kind} {key} is already recorded with different {', '.join(diffs)}. "
            "Recorded policy history is immutable: publish a new version that supersedes it."
        )


def _clause_fields(c: ClauseSource) -> dict[str, Any]:
    return {
        "section": c.section,
        "heading": c.heading,
        "content": c.content,
        "content_sha256": c.content_sha256,
        "effective_from": c.effective_from,
        "effective_to": c.effective_to,
        "recorded_at": c.recorded_at,
        "priority": c.priority,
        "region": c.region,
        "applicable_account_tier": c.tier,
        "product_category": c.category,
        "refund_reason": c.reason,
        "parameters": c.parameters,
    }


def _version_fields(doc: DocumentSource, v: VersionSource) -> dict[str, Any]:
    return {
        "version_label": v.label,
        "version_kind": v.kind.value,
        "effective_from": v.effective_from,
        "effective_to": v.effective_to,
        "published_on": v.published_on,
        "recorded_at": v.recorded_at,
        "change_summary": v.summary,
        "source_sha256": doc.version_sha256(v.number),
    }


def ingest_corpus(session: Session, docs: list[DocumentSource]) -> IngestReport:
    """Insert whatever is new. Runs inside the caller's transaction."""
    report = IngestReport()
    clause_rows: dict[str, PolicyClause] = {}

    for doc in docs:
        doc_id = stable_id("policy_document", doc.document_id)
        row = session.get(PolicyDocument, doc_id)
        doc_fields = {
            "document_id": doc.document_id,
            "title": doc.title,
            "owner_team": doc.owner_team,
            "source_path": doc.source_path,
        }
        if row is None:
            session.add(PolicyDocument(id=doc_id, **doc_fields))
            report.documents_created += 1
        else:
            _compare("document", doc.document_id, vars(row), doc_fields)

        for v in doc.versions:
            version_id = stable_id("policy_version", doc.document_id, v.number)
            vrow = session.get(PolicyVersion, version_id)
            fields = _version_fields(doc, v)
            if vrow is None:
                session.add(
                    PolicyVersion(
                        id=version_id,
                        policy_document_id=doc_id,
                        version_number=v.number,
                        **fields,
                    )
                )
                report.versions_created += 1
                session.add(
                    AuditEvent(
                        event_type="POLICY_VERSION_RECORDED",
                        actor_type=ActorType.SYSTEM,
                        actor_id="policy-ingest",
                        entity_type="policy_version",
                        entity_id=f"{doc.document_id}@v{v.number}",
                        payload={
                            "label": v.label,
                            "kind": v.kind.value,
                            "effective_from": v.effective_from.isoformat(),
                            "source_sha256": fields["source_sha256"],
                        },
                        occurred_at=utcnow(),
                    )
                )
            else:
                _compare("version", f"{doc.document_id}@v{v.number}", vars(vrow), fields)
        session.flush()

        for c in doc.clauses:
            clause_id = stable_id("policy_clause", c.clause_id)
            crow = session.get(PolicyClause, clause_id)
            fields = _clause_fields(c)
            if crow is None:
                crow = PolicyClause(
                    id=clause_id,
                    clause_id=c.clause_id,
                    policy_document_id=doc_id,
                    policy_version_id=stable_id("policy_version", doc.document_id, c.version),
                    **fields,
                )
                session.add(crow)
                report.clauses_created += 1
                report.created_clause_ids.append(c.clause_id)
            else:
                expected_version = stable_id("policy_version", doc.document_id, c.version)
                _compare(
                    "clause",
                    c.clause_id,
                    {**vars(crow), "policy_version_id": crow.policy_version_id},
                    {**fields, "policy_version_id": expected_version},
                )
                report.unchanged_clauses += 1
            clause_rows[c.clause_id] = crow
    session.flush()
    _refuse_dropped_history(session, docs)

    created = set(report.created_clause_ids)
    for doc in docs:
        for c in doc.clauses:
            edges: list[tuple[str, PolicyRelationshipType, dict[str, Any]]] = []
            edges += [
                (t, PolicyRelationshipType.SUPERSEDES, {"effective_from": c.effective_from})
                for t in c.supersedes
            ]
            edges += [(t, PolicyRelationshipType.REFERENCES, {}) for t in c.references]
            edges += [
                (d.clause, PolicyRelationshipType.CONFLICTS_WITH, _conflict_fields(d))
                for d in c.conflicts_with
            ]
            for target, rel_type, extra in edges:
                rel_id = stable_id("policy_relationship", c.clause_id, target, rel_type.value)
                fields = {
                    "effective_from": extra.get("effective_from"),
                    "resolution": extra.get("resolution"),
                    "note": extra.get("note") or _default_note(c, target, rel_type),
                    "recorded_at": c.recorded_at,
                }
                existing = session.get(PolicyRelationship, rel_id)
                if existing is None:
                    if c.clause_id not in created:
                        # It would be stamped with the clause's old recorded_at.
                        raise PolicyHistoryError(
                            f"clause {c.clause_id} is already recorded without "
                            f"{rel_type.value} {target}. Recorded policy history is immutable: "
                            "declare the relationship on a clause of a new version."
                        )
                    session.add(
                        PolicyRelationship(
                            id=rel_id,
                            source_clause_id=clause_rows[c.clause_id].id,
                            target_clause_id=clause_rows[target].id,
                            relationship_type=rel_type.value,
                            **fields,
                        )
                    )
                    report.relationships_created += 1
                else:
                    _compare("relationship", f"{c.clause_id}->{target}", vars(existing), fields)
    session.flush()
    return report


def _refuse_dropped_history(session: Session, docs: list[DocumentSource]) -> None:
    """Everything recorded must still be in the files, or the two would silently diverge."""
    source, target = aliased(PolicyClause), aliased(PolicyClause)
    recorded = {
        *session.scalars(select(PolicyDocument.document_id)),
        *(
            f"{document_id}@v{number}"
            for document_id, number in session.execute(
                select(PolicyDocument.document_id, PolicyVersion.version_number).join(
                    PolicyVersion, PolicyVersion.policy_document_id == PolicyDocument.id
                )
            )
        ),
        *session.scalars(select(PolicyClause.clause_id)),
        *(
            f"{a}->{b} {kind}"
            for a, b, kind in session.execute(
                select(source.clause_id, target.clause_id, PolicyRelationship.relationship_type)
                .join(source, source.id == PolicyRelationship.source_clause_id)
                .join(target, target.id == PolicyRelationship.target_clause_id)
            )
        ),
    }
    incoming = {
        *(d.document_id for d in docs),
        *(f"{d.document_id}@v{v.number}" for d in docs for v in d.versions),
    }
    for clause in (c for d in docs for c in d.clauses):
        incoming.add(clause.clause_id)
        for kind, targets in (
            (PolicyRelationshipType.SUPERSEDES, clause.supersedes),
            (PolicyRelationshipType.REFERENCES, clause.references),
            (PolicyRelationshipType.CONFLICTS_WITH, [d.clause for d in clause.conflicts_with]),
        ):
            incoming.update(f"{clause.clause_id}->{t} {kind.value}" for t in targets)
    dropped = sorted(recorded - incoming)
    if dropped:
        raise PolicyHistoryError(
            f"recorded policy history is missing from the files: {', '.join(dropped)}. "
            "Restore it (an older checkout cannot be ingested over a newer one)."
        )


def _conflict_fields(decl: ConflictDecl) -> dict[str, Any]:
    return {"resolution": decl.resolution.value, "note": decl.note}


def _default_note(c: ClauseSource, target: str, rel_type: PolicyRelationshipType) -> str:
    if rel_type == PolicyRelationshipType.SUPERSEDES:
        return f"{c.clause_id} supersedes {target} from {c.effective_from.isoformat()}"
    return f"{c.clause_id} refers to {target}"


def load_clauses(session: Session, *, recorded_as_of: datetime | None = None) -> list[ClauseSource]:
    """Rebuild ``ClauseSource`` objects from the database, for the resolver and retrieval.

    With ``recorded_as_of``, only clauses and relationships the system knew at that instant
    are returned (transaction-time query).
    """
    stmt = (
        select(PolicyClause, PolicyVersion.version_number, PolicyDocument.document_id)
        .join(PolicyVersion, PolicyVersion.id == PolicyClause.policy_version_id)
        .join(PolicyDocument, PolicyDocument.id == PolicyClause.policy_document_id)
        .order_by(PolicyClause.clause_id)
    )
    if recorded_as_of is not None:
        stmt = stmt.where(PolicyClause.recorded_at <= recorded_as_of)
    rows = session.execute(stmt).all()

    source = aliased(PolicyClause)
    target = aliased(PolicyClause)
    rel_stmt = (
        select(PolicyRelationship, source.clause_id, target.clause_id)
        .join(source, source.id == PolicyRelationship.source_clause_id)
        .join(target, target.id == PolicyRelationship.target_clause_id)
    )
    if recorded_as_of is not None:
        rel_stmt = rel_stmt.where(PolicyRelationship.recorded_at <= recorded_as_of)
    supersedes: dict[str, list[str]] = {}
    references: dict[str, list[str]] = {}
    conflicts: dict[str, list[ConflictDecl]] = {}
    for rel, src, tgt in session.execute(rel_stmt).all():
        if rel.relationship_type == PolicyRelationshipType.SUPERSEDES:
            supersedes.setdefault(src, []).append(tgt)
        elif rel.relationship_type == PolicyRelationshipType.REFERENCES:
            references.setdefault(src, []).append(tgt)
        else:
            conflicts.setdefault(src, []).append(
                ConflictDecl(
                    clause=tgt,
                    resolution=ConflictResolution(rel.resolution or "UNRESOLVED"),
                    note=rel.note,
                )
            )

    return [
        ClauseSource(
            clause_id=row.clause_id,
            document_id=document_id,
            version=version_number,
            section=row.section,
            heading=row.heading,
            content=row.content,
            effective_from=row.effective_from,
            effective_to=row.effective_to,
            recorded_at=row.recorded_at,
            priority=row.priority,
            region=row.region,
            tier=row.applicable_account_tier,
            category=row.product_category,
            reason=row.refund_reason,
            parameters=dict(row.parameters),
            supersedes=tuple(sorted(supersedes.get(row.clause_id, []))),
            conflicts_with=tuple(conflicts.get(row.clause_id, [])),
            references=tuple(sorted(references.get(row.clause_id, []))),
        )
        for row, version_number, document_id in rows
    ]
