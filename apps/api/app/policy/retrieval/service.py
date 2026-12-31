"""Hybrid policy retrieval: BM25 and vector search fused with Reciprocal Rank Fusion.

Keyword retrieval always works. Vector retrieval is used when an embedder is configured and
clause embeddings for that model exist; otherwise the result is marked ``degraded`` with the
reason, and BM25 alone ranks the evidence.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.db.models import (
    PolicyClause,
    PolicyDocument,
    PolicyRelationship,
    PolicyRetrievalMetadata,
    PolicyVersion,
)
from app.db.models.policy import NO_EMBEDDING_MODEL
from app.domain.enums import ALL
from app.policy.retrieval.bm25 import BM25Index
from app.policy.retrieval.embeddings import Embedder, EmbeddingUnavailable
from app.policy.retrieval.fusion import DEFAULT_K, reciprocal_rank_fusion
from app.policy.retrieval.text import expand_query
from app.policy.retrieval.types import (
    MethodRank,
    PolicyEvidence,
    RetrievalMethod,
    RetrievalResult,
)
from app.policy.temporal import CaseScope


@dataclass(frozen=True)
class _ClauseInfo:
    clause_uuid: UUID
    document_id: str
    section: str
    clause_id: str
    version: int
    version_label: str
    effective_from: date
    effective_to: date | None
    heading: str
    content: str
    region: str
    tier: str
    category: str
    reason: str
    supersedes: frozenset[str]

    def in_force(self, on: date) -> bool:
        return self.effective_from <= on and (self.effective_to is None or on < self.effective_to)

    @property
    def scope(self) -> tuple[str, ...]:
        return (self.region, self.tier, self.category, self.reason)


def _facts(scope: CaseScope | None) -> tuple[str | None, ...]:
    if scope is None:
        return (None, None, None, None)
    return (scope.region, scope.tier, scope.category, scope.reason)


def _contradicts(info: _ClauseInfo, facts: tuple[str | None, ...]) -> bool:
    """Only a known fact rules a clause out. Whether it truly applies is the resolver's call."""
    return any(
        fact is not None and s not in (ALL, fact) for s, fact in zip(info.scope, facts, strict=True)
    )


def _replaces(new: _ClauseInfo, old: _ClauseInfo, facts: tuple[str | None, ...]) -> bool:
    """Whether ``new`` applies to every case ``old`` could apply to, given the known facts."""
    return old.clause_id in new.supersedes and all(
        n in (ALL, fact) or (fact is None and n == o)
        for n, o, fact in zip(new.scope, old.scope, facts, strict=True)
    )


# Each known fact a clause is written for lifts it about three ranks (1/61 is 5% above 1/64).
# Enough to prefer a specific rule among similar ones, not to bury the clause that answers.
SCOPE_BOOST = 0.05


class VectorUnavailable(RuntimeError):
    pass


class PolicyRetriever:
    def __init__(
        self,
        session: Session,
        *,
        embedder: Embedder | None = None,
        rrf_k: int = DEFAULT_K,
        candidate_depth: int = 20,
    ) -> None:
        self._session = session
        self._embedder = embedder
        self._rrf_k = rrf_k
        self._depth = candidate_depth
        rows = session.execute(
            select(
                PolicyRetrievalMetadata.index_text,
                PolicyClause,
                PolicyDocument.document_id,
                PolicyVersion.version_number,
                PolicyVersion.version_label,
            )
            .join(PolicyClause, PolicyClause.id == PolicyRetrievalMetadata.policy_clause_id)
            .join(PolicyDocument, PolicyDocument.id == PolicyClause.policy_document_id)
            .join(PolicyVersion, PolicyVersion.id == PolicyClause.policy_version_id)
            .where(PolicyRetrievalMetadata.embedding_model == NO_EMBEDDING_MODEL)
            .order_by(PolicyClause.clause_id)
        ).all()
        if not rows:
            raise RuntimeError("policy index is empty: run `python -m app.cli index-policies`")
        clauses = session.scalar(select(func.count()).select_from(PolicyClause)) or 0
        if clauses != len(rows):
            raise RuntimeError(
                f"policy index is stale ({len(rows)} of {clauses} clauses): "
                "run `python -m app.cli index-policies`"
            )
        supersedes: dict[str, set[str]] = {}
        source = aliased(PolicyClause)
        target = aliased(PolicyClause)
        relationship_rows = session.execute(
            select(source.clause_id, target.clause_id)
            .join(PolicyRelationship, PolicyRelationship.source_clause_id == source.id)
            .join(target, PolicyRelationship.target_clause_id == target.id)
            .where(PolicyRelationship.relationship_type == "SUPERSEDES")
        ).all()
        for source_id, target_id in relationship_rows:
            supersedes.setdefault(source_id, set()).add(target_id)
        self._info: dict[str, _ClauseInfo] = {}
        texts: list[tuple[str, str]] = []
        for index_text, clause, document_id, version_number, version_label in rows:
            self._info[clause.clause_id] = _ClauseInfo(
                clause_uuid=clause.id,
                document_id=document_id,
                section=clause.section,
                clause_id=clause.clause_id,
                version=version_number,
                version_label=version_label,
                effective_from=clause.effective_from,
                effective_to=clause.effective_to,
                heading=clause.heading,
                content=clause.content,
                region=clause.region,
                tier=clause.applicable_account_tier,
                category=clause.product_category,
                reason=clause.refund_reason,
                supersedes=frozenset(supersedes.get(clause.clause_id, set())),
            )
            texts.append((clause.clause_id, index_text))
        self._bm25 = BM25Index(texts)

    def _candidates(
        self, hits: list[tuple[str, float]], on: date | None, scope: CaseScope | None
    ) -> list[tuple[str, float]]:
        """Drop clauses the date or a known fact rules out. A superseded clause passes its
        score to its replacement: a question matching the old rule is about the new one."""
        facts = _facts(scope)
        live = [
            info
            for info in self._info.values()
            if not _contradicts(info, facts) and (on is None or info.in_force(on))
        ]
        ids = {info.clause_id for info in live}
        best: dict[str, float] = {}

        def add(key: str, score: float) -> None:
            info = self._info[key]
            newer = [i for i in live if on is not None and _replaces(i, info, facts)]
            for replacement in newer:
                add(replacement.clause_id, score)
            if not newer:
                best[key] = max(score, best.get(key, score))

        for key, score in hits:
            if key in ids:
                add(key, score)
        return sorted(best.items(), key=lambda hit: (-hit[1], hit[0]))[: self._depth]

    def _bm25_ranking(
        self, query: str, in_force_on: date | None, scope: CaseScope | None
    ) -> list[tuple[str, float]]:
        hits = self._bm25.search(expand_query(query), limit=len(self._info))
        return self._candidates([(h.key, h.score) for h in hits], in_force_on, scope)

    def _vector_ranking(
        self, query: str, in_force_on: date | None, scope: CaseScope | None
    ) -> tuple[list[tuple[str, float]], str | None]:
        """The ranking, and a warning if some clauses have no usable embedding."""
        if self._embedder is None:
            raise VectorUnavailable("no embedder configured")
        model, version = self._embedder.model_name, self._embedder.model_version
        try:
            query_vector = self._embedder.embed_query(query)
        except EmbeddingUnavailable as exc:
            raise VectorUnavailable(str(exc)) from exc
        # The corpus is small and has no vector index, so every clause is scored and the same
        # filters as for keywords run afterwards.
        distance = PolicyRetrievalMetadata.embedding.cosine_distance(query_vector)
        rows = self._session.execute(
            select(
                PolicyClause.clause_id, PolicyRetrievalMetadata.embedding_model_version, distance
            )
            .join(PolicyClause, PolicyClause.id == PolicyRetrievalMetadata.policy_clause_id)
            .where(PolicyRetrievalMetadata.embedding_model == model)
        ).all()
        if not rows:
            raise VectorUnavailable(f"no embeddings indexed for model {model}")
        hits = [(key, 1.0 - float(dist)) for key, stored, dist in rows if stored == version]
        if not hits:
            raise VectorUnavailable(f"the index was built with another version of {model}")
        missing = len(self._info) - len(hits)
        warning = f"{missing} clauses have no current embedding; re-index" if missing else None
        return self._candidates(hits, in_force_on, scope), warning

    def search(
        self,
        query: str,
        *,
        limit: int = 5,
        in_force_on: date | None = None,
        scope: CaseScope | None = None,
        methods: Sequence[RetrievalMethod] = (RetrievalMethod.BM25, RetrievalMethod.VECTOR),
    ) -> RetrievalResult:
        """Rank candidate clauses. Pass ``in_force_on`` (the governing date) for a real case:
        without it, expired and superseded versions are returned side by side."""
        rankings: dict[RetrievalMethod, list[tuple[str, float]]] = {}
        degraded_reason: str | None = None
        if RetrievalMethod.BM25 in methods:
            rankings[RetrievalMethod.BM25] = self._bm25_ranking(query, in_force_on, scope)
        if RetrievalMethod.VECTOR in methods:
            try:
                rankings[RetrievalMethod.VECTOR], degraded_reason = self._vector_ranking(
                    query, in_force_on, scope
                )
            except VectorUnavailable as exc:
                degraded_reason = f"vector retrieval unavailable: {exc}"
                if RetrievalMethod.BM25 not in rankings:  # keyword fallback
                    rankings[RetrievalMethod.BM25] = self._bm25_ranking(query, in_force_on, scope)

        fused = reciprocal_rank_fusion(
            {m.value: [key for key, _ in r] for m, r in rankings.items()}, k=self._rrf_k
        )
        raw = {(m.value, key): score for m, r in rankings.items() for key, score in r}
        facts = _facts(scope)
        matches = {
            item.key: sum(
                fact is not None and s == fact
                for s, fact in zip(self._info[item.key].scope, facts, strict=True)
            )
            for item in fused
        }
        fused.sort(key=lambda i: -i.score * (1 + SCOPE_BOOST * matches[i.key]))  # stable
        evidence = []
        for position, item in enumerate(fused[:limit], start=1):
            info = self._info[item.key]
            method_ranks = tuple(
                MethodRank(RetrievalMethod(m), rank, raw[(m, item.key)])
                for m, rank in sorted(item.ranks.items())
            )
            evidence.append(
                PolicyEvidence(
                    document_id=info.document_id,
                    section=info.section,
                    clause_id=info.clause_id,
                    policy_version=info.version,
                    version_label=info.version_label,
                    effective_from=info.effective_from,
                    effective_to=info.effective_to,
                    heading=info.heading,
                    content=info.content,
                    retrieval_methods=tuple(r.method for r in method_ranks),
                    method_ranks=method_ranks,
                    fused_rank=position,
                    rrf_score=item.score,
                    scope_matches=matches[item.key],
                )
            )
        used = tuple(m for m in (RetrievalMethod.BM25, RetrievalMethod.VECTOR) if m in rankings)
        return RetrievalResult(
            query=query,
            evidence=tuple(evidence),
            methods_used=used,
            fusion=f"rrf(k={self._rrf_k})",
            degraded=degraded_reason is not None,
            degradation_reason=degraded_reason,
            in_force_on=in_force_on,
            embedding_model=(
                self._embedder.model_name
                if self._embedder is not None and RetrievalMethod.VECTOR in rankings
                else None
            ),
        )
