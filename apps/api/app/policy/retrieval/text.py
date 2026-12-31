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

# Everyday product words -> the category words the policies use. Applied to queries only.
CATEGORY_WORDS = {
    "electronics": (
        "camera charger earbud earphone gadget headphone headset laptop mobile phone "
        "smartphone smartwatch speaker tablet television tv"
    ),
    "perishable": "bread cake flower food fruit grocery mango meat milk sweet vegetable",
    "personal care": "cosmetic cream lipstick makeup perfume razor shampoo soap toothbrush trimmer",
}


def _fold(word: str) -> str:
    """Conservative plural folding so 'returns' matches 'return'. Not a full stemmer."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    return [_fold(w) for w in _WORD.findall(text.lower()) if w not in STOPWORDS]


def expand_query(query: str) -> str:
    """Append the policies' word for any product named, keeping the customer's own words."""
    words = set(tokenize(query))
    added = [term for term, products in CATEGORY_WORDS.items() if words & set(products.split())]
    return " ".join([query, *added])
