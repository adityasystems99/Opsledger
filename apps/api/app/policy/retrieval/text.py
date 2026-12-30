"""Tokenisation for keyword retrieval: lower-case, alphanumeric words, light plural folding."""

from __future__ import annotations

import re

_WORD = re.compile(r"[a-z0-9]+")

STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "may",
        "me",
        "my",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "so",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "to",
        "under",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "within",
        "would",
        "you",
        "your",
    ]
)

SYNONYMS = {
    "earbud": "electronics",
}
PRODUCT_CATEGORIES = {
    "earbud": "ELECTRONICS",
}


def _fold(word: str) -> str:
    """Conservative plural folding so 'returns' matches 'return'. Not a full stemmer."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    return [
        SYNONYMS.get(_fold(raw), _fold(raw))
        for raw in _WORD.findall(text.lower())
        if raw not in STOPWORDS
    ]


def inferred_category(text: str) -> str | None:
    terms = {_fold(raw) for raw in _WORD.findall(text.lower())}
    return next((category for term, category in PRODUCT_CATEGORIES.items() if term in terms), None)
