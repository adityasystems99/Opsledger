"""Structured retrieval evidence.

Ranking is not proof. ``rrf_score`` and the per-method ``raw_score`` values order candidates;
they are not probabilities and say nothing about whether a clause supports a claim. Retrieval
returns candidates even for questions the corpus cannot answer, so whether the evidence is
sufficient is decided by a separate gate (Phase 5), never by a score threshold here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class RetrievalMethod(StrEnum):
    BM25 = "bm25"
    VECTOR = "vector"


@dataclass(frozen=True)
class MethodRank:
    method: RetrievalMethod
    rank: int  # 1-based position in that method's ranking
    # BM25 score or cosine similarity, comparable only within one method. A clause standing in
    # for one it supersedes carries that clause's score when it is higher.
    raw_score: float


@dataclass(frozen=True)
class PolicyEvidence:
    document_id: str
    section: str
    clause_id: str
    policy_version: int
    version_label: str
    effective_from: date
    effective_to: date | None
    heading: str
    content: str
    retrieval_methods: tuple[RetrievalMethod, ...]
    method_ranks: tuple[MethodRank, ...]
    fused_rank: int
    rrf_score: float
    scope_matches: int = 0  # known case facts this clause is written specifically for

    @property
    def citation(self) -> str:
        return f"{self.document_id} §{self.section} (v{self.policy_version})"


@dataclass(frozen=True)
class RetrievalResult:
    query: str
    evidence: tuple[PolicyEvidence, ...]
    methods_used: tuple[RetrievalMethod, ...]
    fusion: str  # e.g. "rrf(k=60)"
    degraded: bool  # True when vector retrieval was requested but unavailable
    degradation_reason: str | None
    in_force_on: date | None
    embedding_model: str | None
