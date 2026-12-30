"""Reciprocal Rank Fusion (Cormack, Clarke and Buettcher, SIGIR 2009).

    rrf(d) = sum over rankings r containing d of 1 / (k + rank_r(d)),   rank is 1-based

RRF combines rankings, not scores: it ignores the raw scores entirely, which is why BM25 and
cosine similarity (different scales) can be fused. The result is an ordering. The fused
value is not a probability or a confidence and must not be thresholded as one.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

DEFAULT_K = 60


@dataclass(frozen=True)
class FusedItem:
    key: str
    score: float
    ranks: dict[str, int]  # method -> 1-based rank, only for methods that returned the key


def reciprocal_rank_fusion(
    rankings: Mapping[str, Sequence[str]], *, k: int = DEFAULT_K
) -> list[FusedItem]:
    """Fuse ranked key lists. Ties: more methods first, then best single rank, then key."""
    if k < 1:
        raise ValueError("k must be at least 1")
    scores: dict[str, float] = {}
    ranks: dict[str, dict[str, int]] = {}
    for method, ranking in rankings.items():
        if len(set(ranking)) != len(ranking):
            raise ValueError(f"ranking {method!r} contains duplicates")
        for position, key in enumerate(ranking, start=1):
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + position)
            ranks.setdefault(key, {})[method] = position
    items = [FusedItem(key, scores[key], ranks[key]) for key in scores]
    items.sort(key=lambda i: (-i.score, -len(i.ranks), min(i.ranks.values()), i.key))
    return items
