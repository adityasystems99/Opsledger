"""Tokeniser, BM25, RRF, the pgvector path, keyword fallback and structured evidence.

The vector tests use ``HashingEmbedder``: deterministic and model-free. They prove the
plumbing (storage, cosine search, fusion, fallback), not semantic retrieval quality.
"""

from __future__ import annotations

import dataclasses
import math
import subprocess
import sys
from collections.abc import Sequence
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.policy.indexing import PolicyIndexError, index_policies
from app.policy.retrieval import PolicyRetriever, RetrievalMethod
from app.policy.retrieval.bm25 import BM25Index
from app.policy.retrieval.embeddings import (
    EmbeddingUnavailable,
    HashingEmbedder,
    weights_revision,
)
from app.policy.retrieval.fusion import reciprocal_rank_fusion
from app.policy.retrieval.text import tokenize
from app.policy.retrieval.types import PolicyEvidence, RetrievalResult
from tests.conftest import API_DIR, scalar

BOTH = (RetrievalMethod.BM25, RetrievalMethod.VECTOR)


# --- tokeniser and BM25 ---------------------------------------------------------------------


def test_tokenizer_lowercases_drops_stopwords_and_folds_plurals() -> None:
    assert tokenize("The Returns of the policies, and ADDRESS status!") == [
        "return",
        "policy",
        "address",
        "status",
    ]


def test_bm25_matches_hand_computation() -> None:
    index = BM25Index(
        [("d1", "refund window"), ("d2", "refund refund shipping"), ("d3", "warranty")]
    )
    # N=3, n(refund)=2, idf=ln(1+(3-2+0.5)/(2+0.5))=ln 1.6; avgdl=2
    idf = math.log(1.6)
    assert index.idf("refund") == pytest.approx(idf)
    hits = index.search("refund")
    assert [h.key for h in hits] == ["d2", "d1"]
    assert hits[0].score == pytest.approx(idf * 2 * 2.5 / (2 + 1.5 * (0.25 + 0.75 * 1.5)))
    assert hits[1].score == pytest.approx(idf)


def test_bm25_returns_nothing_for_unknown_terms() -> None:
    assert BM25Index([("d1", "refund window")]).search("cryptocurrency") == []


def test_bm25_needs_documents() -> None:
    with pytest.raises(ValueError, match="at least one"):
        BM25Index([])


# --- Reciprocal Rank Fusion ------------------------------------------------------------------


def test_rrf_matches_hand_computation() -> None:
    fused = reciprocal_rank_fusion({"a": ["x", "y", "z"], "b": ["y", "w", "x"]}, k=60)
    assert [f.key for f in fused] == ["y", "x", "w", "z"]
    assert fused[0].score == pytest.approx(1 / 62 + 1 / 61)
    assert fused[1].score == pytest.approx(1 / 61 + 1 / 63)
    assert fused[2].score == pytest.approx(1 / 62)
    assert fused[3].score == pytest.approx(1 / 63)
    assert fused[0].ranks == {"a": 2, "b": 1}


def test_rrf_ties_are_broken_deterministically() -> None:
    first = reciprocal_rank_fusion({"a": ["b", "a"], "b": ["a", "b"]})
    second = reciprocal_rank_fusion({"b": ["a", "b"], "a": ["b", "a"]})
    assert [f.key for f in first] == [f.key for f in second] == ["a", "b"]


def test_rrf_rejects_duplicates_and_bad_k() -> None:
    with pytest.raises(ValueError, match="duplicates"):
        reciprocal_rank_fusion({"a": ["x", "x"]})
    with pytest.raises(ValueError, match="k must be"):
        reciprocal_rank_fusion({"a": ["x"]}, k=0)


def test_evidence_types_carry_no_confidence_or_support_claim() -> None:
    """Ranking and sufficiency are separate: nothing here asserts a claim is supported."""
    names = {f.name for f in dataclasses.fields(PolicyEvidence)}
    names |= {f.name for f in dataclasses.fields(RetrievalResult)}
    assert not names & {"confidence", "probability", "supported", "sufficient", "is_answer"}


def test_weights_revision_is_read_from_the_cache_path() -> None:
    revision = "a" * 40
    assert weights_revision(f"/cache/models--x/snapshots/{revision}") == revision
    assert weights_revision("/somewhere/else/model") == "unknown"
    assert weights_revision(None) == "unknown"


# --- retrieval over the indexed corpus -------------------------------------------------------


@pytest.mark.integration
def test_keyword_retrieval_returns_structured_evidence(db: Session) -> None:
    result = PolicyRetriever(db).search(
        "electronics return window", methods=(RetrievalMethod.BM25,)
    )
    assert result.methods_used == (RetrievalMethod.BM25,)
    assert not result.degraded
    top = result.evidence[0]
    assert top.clause_id == "POL-01-2.2"
    assert top.document_id == "POL-01"
    assert top.section == "2.2"
    assert top.policy_version == 1
    assert top.effective_from == date(2025, 4, 1)
    assert top.effective_to is None
    assert top.retrieval_methods == (RetrievalMethod.BM25,)
    assert (top.fused_rank, top.method_ranks[0].rank) == (1, 1)
    assert "7 days" in top.content
    assert top.citation == "POL-01 §2.2 (v1)"
    assert [e.fused_rank for e in result.evidence] == list(range(1, len(result.evidence) + 1))


@pytest.mark.integration
@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("damaged perishable food refund", "POL-01-2.3"),
        ("how many retries for the payment provider", "POL-09-2.1"),
        ("lost shipment no carrier scan", "POL-02-3.1"),
        ("cancel an order before dispatch", "POL-08-1.1"),
        ("discount allocation on partial refund", "POL-07-1.2"),
    ],
)
def test_keyword_retrieval_sanity_queries(db: Session, query: str, expected: str) -> None:
    result = PolicyRetriever(db).search(query, limit=5, methods=(RetrievalMethod.BM25,))
    assert expected in [e.clause_id for e in result.evidence]


@pytest.mark.integration
def test_unanswerable_question_still_returns_ranked_candidates(db: Session) -> None:
    """A score is not proof: the corpus has no price-matching rule, yet words still match."""
    result = PolicyRetriever(db).search("do you price match other shops")
    assert result.evidence, "candidates are returned; sufficiency is a separate Phase 5 gate"
    assert not any("price match" in e.content.lower() for e in result.evidence)


@pytest.mark.integration
def test_date_filter_excludes_clauses_not_in_force(db: Session) -> None:
    retriever = PolicyRetriever(db)

    def ids(on: date | None) -> list[str]:
        result = retriever.search("standard return window", limit=10, in_force_on=on)
        return [e.clause_id for e in result.evidence]

    assert "POL-01-A1.1" not in ids(date(2026, 11, 1))
    assert "POL-01-F1.1" in ids(date(2026, 11, 1))
    assert "POL-01-A1.1" in ids(date(2026, 12, 2))
    assert "POL-01-F1.1" not in ids(date(2026, 12, 2))
    assert {"POL-01-A1.1", "POL-01-F1.1"} <= set(ids(None))


@pytest.mark.integration
def test_hybrid_retrieval_fuses_both_methods(db: Session) -> None:
    embedder = HashingEmbedder()
    report = index_policies(db, embedder)
    assert report.vector_rows_created == scalar(db, "SELECT count(*) FROM policy_clauses")
    result = PolicyRetriever(db, embedder=embedder).search(
        "electronics return window", methods=BOTH
    )
    assert result.methods_used == BOTH
    assert not result.degraded
    assert result.fusion == "rrf(k=60)"
    assert result.embedding_model == embedder.model_name
    top = result.evidence[0]
    assert set(top.retrieval_methods) == set(BOTH)
    assert top.rrf_score == pytest.approx(sum(1 / (60 + r.rank) for r in top.method_ranks))
    scores = [e.rrf_score for e in result.evidence]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.integration
def test_vector_ranking_orders_by_cosine_similarity(db: Session) -> None:
    embedder = HashingEmbedder()
    index_policies(db, embedder)
    retriever = PolicyRetriever(db, embedder=embedder)
    result = retriever.search(
        "electronics return window", limit=10, methods=(RetrievalMethod.VECTOR,)
    )
    sims = [e.method_ranks[0].raw_score for e in result.evidence]
    assert sims == sorted(sims, reverse=True)
    assert all(-1.0001 <= s <= 1.0001 for s in sims)


@pytest.mark.integration
def test_vector_without_embeddings_falls_back_to_keywords(db: Session) -> None:
    result = PolicyRetriever(db, embedder=HashingEmbedder()).search(
        "electronics return window", methods=(RetrievalMethod.VECTOR,)
    )
    assert result.degraded
    assert "no embeddings indexed" in (result.degradation_reason or "")
    assert result.methods_used == (RetrievalMethod.BM25,)
    assert result.evidence[0].clause_id == "POL-01-2.2"


@pytest.mark.integration
def test_broken_embedding_inference_falls_back_to_keywords(db: Session) -> None:
    class Broken(HashingEmbedder):
        def embed_query(self, text: str) -> list[float]:
            raise EmbeddingUnavailable("model failed to load")

    index_policies(db, Broken())
    result = PolicyRetriever(db, embedder=Broken()).search("electronics return window")
    assert result.degraded
    assert "model failed to load" in (result.degradation_reason or "")
    assert result.methods_used == (RetrievalMethod.BM25,)
    assert result.evidence


@pytest.mark.integration
def test_no_embedder_is_reported_as_degraded(db: Session) -> None:
    result = PolicyRetriever(db).search("electronics return window")
    assert result.degraded
    assert result.embedding_model is None


@pytest.mark.integration
def test_indexing_records_model_information_and_is_idempotent(db: Session) -> None:
    embedder = HashingEmbedder()
    first = index_policies(db, embedder)
    second = index_policies(db, embedder)
    assert first.vector_rows_created > 0
    assert (second.vector_rows_created, second.keyword_rows_created) == (0, 0)
    clauses = scalar(db, "SELECT count(*) FROM policy_clauses")
    row = db.execute(
        text(
            "SELECT count(*), min(embedding_model_version), min(embedding_dimensions) "
            "FROM policy_retrieval_metadata WHERE embedding_model = :m"
        ),
        {"m": embedder.model_name},
    ).one()
    assert tuple(row) == (clauses, embedder.model_version, 384)


@pytest.mark.integration
def test_a_different_model_version_requires_an_explicit_rebuild(db: Session) -> None:
    index_policies(db, HashingEmbedder())

    class Upgraded(HashingEmbedder):
        @property
        def model_version(self) -> str:
            return "v2"

    with pytest.raises(PolicyIndexError, match="--rebuild-vectors"):
        index_policies(db, Upgraded())
    assert index_policies(db, Upgraded(), rebuild_vectors=True).vector_rows_created > 0


@pytest.mark.integration
def test_wrong_vector_size_is_refused(db: Session) -> None:
    class Short(HashingEmbedder):
        def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
            return [[0.0, 1.0] for _ in texts]

    with pytest.raises(PolicyIndexError, match="2 dimensions"):
        index_policies(db, Short())


def test_application_startup_never_embeds_or_indexes() -> None:
    """Building the web app in a fresh interpreter loads no embedding or indexing code."""
    code = (
        "import sys\n"
        "from pydantic import SecretStr\n"
        "from app.config import Settings\n"
        "from app.main import create_app\n"
        "create_app(Settings(database_url=SecretStr('postgresql://u:p@127.0.0.1:1/x')))\n"
        "bad = [m for m in sys.modules if m == 'fastembed' or m.startswith('app.policy')]\n"
        "print(bad)\n"
    )
    done = subprocess.run(  # noqa: S603 (fixed command, our own interpreter)
        [sys.executable, "-c", code], cwd=API_DIR, capture_output=True, text=True, check=True
    )
    assert done.stdout.strip() == "[]"
