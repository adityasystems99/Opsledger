"""In-process Okapi BM25 over the clause corpus (about 70 clauses; no external service).

PostgreSQL full-text ranking (ts_rank) is not BM25, so the index is built in memory from the
``policy_retrieval_metadata`` rows. Rebuilding it takes milliseconds.

score(D, Q) = sum over query terms t of
    idf(t) * f(t, D) * (k1 + 1) / (f(t, D) + k1 * (1 - b + b * |D| / avgdl))
idf(t) = ln(1 + (N - n(t) + 0.5) / (n(t) + 0.5))      (always positive)
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from app.policy.retrieval.text import tokenize


@dataclass(frozen=True)
class ScoredDoc:
    key: str
    score: float


class BM25Index:
    def __init__(
        self, documents: Sequence[tuple[str, str]], *, k1: float = 1.5, b: float = 0.75
    ) -> None:
        """``documents`` is a sequence of (key, text)."""
        if not documents:
            raise ValueError("BM25 index needs at least one document")
        self.k1 = k1
        self.b = b
        self._keys = [key for key, _ in documents]
        self._tf = [Counter(tokenize(text)) for _, text in documents]
        self._len = [sum(tf.values()) for tf in self._tf]
        self._avgdl = sum(self._len) / len(self._len)
        df: Counter[str] = Counter()
        for tf in self._tf:
            df.update(tf.keys())
        n = len(documents)
        self._idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def idf(self, term: str) -> float:
        return self._idf.get(term, 0.0)

    def score(self, query: str, index: int) -> float:
        tf, dl = self._tf[index], self._len[index]
        total = 0.0
        for term in tokenize(query):
            f = tf.get(term, 0)
            if f:
                denom = f + self.k1 * (1 - self.b + self.b * dl / self._avgdl)
                total += self._idf[term] * f * (self.k1 + 1) / denom
        return total

    def search(self, query: str, *, limit: int = 10) -> list[ScoredDoc]:
        """Documents with a positive score, best first; ties broken by key for determinism."""
        scored = [ScoredDoc(key, self.score(query, i)) for i, key in enumerate(self._keys)]
        hits = [s for s in scored if s.score > 0]
        hits.sort(key=lambda s: (-s.score, s.key))
        return hits[:limit]
