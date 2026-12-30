"""Build ``policy_retrieval_metadata``: the explicit indexing step.

Always writes one keyword row per clause (embedding model ``none``), which is all BM25
needs. With an embedder it also writes one vector row per clause for that model, recording
the model name, version and dimensions. Re-running is a no-op for rows that already exist.
Nothing here runs at application start-up.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.db.models import PolicyClause, PolicyDocument, PolicyRetrievalMetadata
from app.db.models.policy import NO_EMBEDDING_MODEL
from app.domain.ids import stable_id
from app.policy.corpus import sha256_text
from app.policy.retrieval.embeddings import Embedder
from app.policy.retrieval.text import tokenize

INDEXER_VERSION = "1"


class PolicyIndexError(RuntimeError):
    """Existing index rows disagree with the clause text or embedding model version."""


@dataclass
class IndexReport:
    keyword_rows_created: int = 0
    vector_rows_created: int = 0
    rows_unchanged: int = 0
    embedding_model: str | None = None
    embedding_model_version: str | None = None


def build_index_text(document_id: str, document_title: str, heading: str, content: str) -> str:
    return f"{document_id} {document_title}. {heading}. {content}"


def index_policies(
    session: Session, embedder: Embedder | None = None, *, rebuild_vectors: bool = False
) -> IndexReport:
    report = IndexReport()
    rows = session.execute(
        select(PolicyClause, PolicyDocument.document_id, PolicyDocument.title)
        .join(PolicyDocument, PolicyDocument.id == PolicyClause.policy_document_id)
        .order_by(PolicyClause.clause_id)
    ).all()
    texts = {
        clause.id: build_index_text(doc_id, title, clause.heading, clause.content)
        for clause, doc_id, title in rows
    }
    models = [NO_EMBEDDING_MODEL]
    if embedder is not None:
        models.append(embedder.model_name)
        report.embedding_model = embedder.model_name
        report.embedding_model_version = embedder.model_version
        if rebuild_vectors:
            session.execute(
                delete(PolicyRetrievalMetadata).where(
                    PolicyRetrievalMetadata.embedding_model == embedder.model_name
                )
            )

    existing = {
        (r.policy_clause_id, r.embedding_model): r
        for r in session.scalars(
            select(PolicyRetrievalMetadata).where(
                PolicyRetrievalMetadata.embedding_model.in_(models)
            )
        )
    }
    missing_vectors: list[PolicyClause] = []
    now = utcnow()
    for clause, _doc_id, _title in rows:
        text = texts[clause.id]
        digest = sha256_text(text)
        for model in models:
            row = existing.get((clause.id, model))
            if row is not None:
                if row.text_sha256 != digest:
                    raise PolicyIndexError(
                        f"index text for {clause.clause_id} changed under {model}"
                    )
                if (
                    embedder is not None
                    and model == embedder.model_name
                    and (row.embedding_model_version != embedder.model_version)
                ):
                    raise PolicyIndexError(
                        f"{clause.clause_id} was embedded with {row.embedding_model_version}, "
                        f"not {embedder.model_version}; re-run with --rebuild-vectors"
                    )
                report.rows_unchanged += 1
            elif model == NO_EMBEDDING_MODEL:
                session.add(
                    PolicyRetrievalMetadata(
                        id=stable_id("retrieval", clause.clause_id, model),
                        policy_clause_id=clause.id,
                        index_text=text,
                        text_sha256=digest,
                        token_count=len(tokenize(text)),
                        embedding_model=NO_EMBEDDING_MODEL,
                        embedding_model_version=None,
                        embedding_dimensions=None,
                        embedding=None,
                        indexer_version=INDEXER_VERSION,
                        indexed_at=now,
                    )
                )
                report.keyword_rows_created += 1
            else:
                missing_vectors.append(clause)

    if embedder is not None and missing_vectors:
        vectors = embedder.embed_documents([texts[c.id] for c in missing_vectors])
        for clause, vector in zip(missing_vectors, vectors, strict=True):
            if len(vector) != embedder.dimensions:
                raise PolicyIndexError(f"{embedder.model_name} returned {len(vector)} dimensions")
            text = texts[clause.id]
            session.add(
                PolicyRetrievalMetadata(
                    id=stable_id("retrieval", clause.clause_id, embedder.model_name),
                    policy_clause_id=clause.id,
                    index_text=text,
                    text_sha256=sha256_text(text),
                    token_count=len(tokenize(text)),
                    embedding_model=embedder.model_name,
                    embedding_model_version=embedder.model_version,
                    embedding_dimensions=embedder.dimensions,
                    embedding=vector,
                    indexer_version=INDEXER_VERSION,
                    indexed_at=now,
                )
            )
            report.vector_rows_created += 1
    session.flush()
    return report
