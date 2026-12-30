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

from sqlalchemy import or_, select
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
from app.policy.retrieval.text import inferred_category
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
    priority: int
    supersedes: frozenset[str]

    def in_force(self, on: date) -> bool:
        return self.effective_from <= on and (self.effective_to is None or on < self.effective_to)

    def admits(self, scope: CaseScope | None) -> bool:
        if scope is None:
            return True
        return all(
            clause_scope in (ALL, fact)
            for clause_scope, fact in (
                (self.region, scope.region),
                (self.tier, scope.tier),
                (self.category, scope.category),
                (self.reason, scope.reason),
            )
        )

    def matching_specificity(self, scope: CaseScope | None) -> int:
        if scope is None:
            return 0
        return sum(
            clause_scope != ALL and clause_scope == fact
            for clause_scope, fact in (
                (self.region, scope.region),
                (self.tier, scope.tier),
                (self.category, scope.category),
                (self.reason, scope.reason),
            )
        )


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
                priority=clause.priority,
                supersedes=frozenset(supersedes.get(clause.clause_id, set())),
            )
            texts.append((clause.clause_id, index_text))
        self._bm25 = BM25Index(texts)

    def _bm25_ranking(
        self, query: str, in_force_on: date | None, scope: CaseScope | None
    ) -> list[tuple[str, float]]:
        hits = self._bm25.search(query, limit=len(self._info))
        allowed = [
            (h.key, h.score)
            for h in hits
            if self._info[h.key].admits(scope)
            and (in_force_on is None or self._info[h.key].in_force(in_force_on))
        ]
        if in_force_on is not None:
            active = [
                info
                for info in self._info.values()
                if info.in_force(in_force_on) and info.admits(scope)
            ]
            superseded = {old for info in active for old in info.supersedes}
            allowed = [(key, score) for key, score in allowed if key not in superseded]
        return self._contextual_ranking(allowed, query, scope)[: self._depth]

    def _contextual_ranking(
        self, ranking: list[tuple[str, float]], query: str, scope: CaseScope | None
    ) -> list[tuple[str, float]]:
        """Prefer matching scope/category candidates; keep method scores as raw diagnostics."""
        category = scope.category if scope is not None else inferred_category(query)
        return sorted(
            ranking,
            key=lambda hit: (
                -self._info[hit[0]].matching_specificity(scope),
                self._info[hit[0]].category != category if category else False,
                -hit[1],
                -self._info[hit[0]].priority,
                hit[0],
            ),
        )

    def _vector_ranking(
        self, query: str, in_force_on: date | None, scope: CaseScope | None
    ) -> list[tuple[str, float]]:
        if self._embedder is None:
            raise VectorUnavailable("no embedder configured")
        model = self._embedder.model_name
        try:
            query_vector = self._embedder.embed_query(query)
        except EmbeddingUnavailable as exc:
            raise VectorUnavailable(str(exc)) from exc
        distance = PolicyRetrievalMetadata.embedding.cosine_distance(query_vector)
        stmt = (
            select(PolicyClause.clause_id, distance.label("distance"))
            .join(PolicyClause, PolicyClause.id == PolicyRetrievalMetadata.policy_clause_id)
            .where(PolicyRetrievalMetadata.embedding_model == model)
        )
        if scope is not None:
            for column, fact in (
                (PolicyClause.region, scope.region),
                (PolicyClause.applicable_account_tier, scope.tier),
                (PolicyClause.product_category, scope.category),
                (PolicyClause.refund_reason, scope.reason),
            ):
                stmt = stmt.where(
                    column == ALL if fact is None else or_(column == ALL, column == fact)
                )
        if in_force_on is not None:
            stmt = stmt.where(
                PolicyClause.effective_from <= in_force_on,
                or_(PolicyClause.effective_to.is_(None), PolicyClause.effective_to > in_force_on),
            )
        rows = self._session.execute(
            stmt.order_by(distance, PolicyClause.clause_id).limit(self._depth)
        ).all()
        if not rows:
            raise VectorUnavailable(f"no embeddings indexed for model {model}")
        ranked = [(clause_id, 1.0 - float(dist)) for clause_id, dist in rows]
        if in_force_on is not None:
            active = [
                info
                for info in self._info.values()
                if info.in_force(in_force_on) and info.admits(scope)
            ]
            superseded = {old for info in active for old in info.supersedes}
            ranked = [(key, score) for key, score in ranked if key not in superseded]
        return self._contextual_ranking(ranked, query, scope)

    def search(
        self,
        query: str,
        *,
        limit: int = 5,
        in_force_on: date | None = None,
        scope: CaseScope | None = None,
        methods: Sequence[RetrievalMethod] = (RetrievalMethod.BM25, RetrievalMethod.VECTOR),
    ) -> RetrievalResult:
        rankings: dict[RetrievalMethod, list[tuple[str, float]]] = {}
        degraded_reason: str | None = None
        if RetrievalMethod.BM25 in methods:
            rankings[RetrievalMethod.BM25] = self._bm25_ranking(query, in_force_on, scope)
        if RetrievalMethod.VECTOR in methods:
            try:
                rankings[RetrievalMethod.VECTOR] = self._vector_ranking(query, in_force_on, scope)
            except VectorUnavailable as exc:
                degraded_reason = f"vector retrieval unavailable: {exc}"
                if RetrievalMethod.BM25 not in rankings:  # keyword fallback
                    rankings[RetrievalMethod.BM25] = self._bm25_ranking(query, in_force_on, scope)

        fused = reciprocal_rank_fusion(
            {m.value: [key for key, _ in r] for m, r in rankings.items()}, k=self._rrf_k
        )
        raw = {(m.value, key): score for m, r in rankings.items() for key, score in r}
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
