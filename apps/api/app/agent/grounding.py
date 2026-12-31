"""The last gate before a reply reaches a customer: is it supported by what was retrieved?

Two kinds of reply are checked, both in code and without a model.

* A policy answer is written by the model (or quoted by the offline rules). It must cite
  clauses that were retrieved, use only numbers found in those clauses, and share most of
  its words with them.
* A record reply is assembled by code from tool results. As an independent check, every
  rupee amount in it must appear in those results, and every cited clause must be one the
  corpus holds.

It checks wording overlap and figures, not meaning: a sentence that reuses a clause's words
to say the opposite would pass. A person still approves every refund.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from decimal import Decimal

from app.policy.retrieval.text import tokenize

MIN_WORD_SUPPORT = 0.5

CLAUSE_ID = re.compile(r"POL-\d\d(?:-[A-Z]?\d+(?:\.\d+)*)?")
# Identifiers carry digits that are not claims about money, days or percentages.
_IDENTIFIER = re.compile(
    r"\b(?:ORD|RFD|CASE|POL)-[A-Z0-9]+(?:[-.][A-Z0-9]+)*"
    r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_MONEY = re.compile(r"(?:₹|\bRs\.?|\bINR)\s?(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
# "one" is left out: it is mostly an article ("one of the items"), not a figure.
_UNITS = [
    "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
    "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
    "nineteen", "twenty",
]  # fmt: skip
_TENS = ["thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety", "hundred"]
_WORDS = {word: Decimal(n) for n, word in enumerate(_UNITS, start=2)} | {
    word: Decimal(n * 10) for n, word in enumerate(_TENS, start=3)
}


def numbers(text: str) -> set[Decimal]:
    """Every figure in ``text``, in digits or in words, ignoring record identifiers."""
    plain = _IDENTIFIER.sub(" ", text)
    found = {Decimal(n.replace(",", "")) for n in _NUMBER.findall(plain)}
    return found | {_WORDS[w] for w in re.findall(r"[a-z]+", plain.lower()) if w in _WORDS}


def check_policy_answer(
    answer: str,
    cited_ids: Collection[str],
    retrieved: dict[str, str],
) -> list[str]:
    """Problems with a drafted answer; empty when it is supported. ``retrieved`` maps each
    retrieved clause id to its text."""
    if not cited_ids:
        return ["it cites no clause"]
    unknown = sorted(set(cited_ids) - set(retrieved))
    if unknown:
        return [f"it cites {', '.join(unknown)}, which was not retrieved"]
    evidence = " ".join(retrieved[i] for i in cited_ids)
    problems = []
    invented = sorted(numbers(answer) - numbers(evidence))
    if invented:
        problems.append(f"figures not in the cited clauses: {', '.join(map(str, invented))}")
    words = set(tokenize(_IDENTIFIER.sub(" ", answer)))
    if not words:
        problems.append("it says nothing")
    else:
        support = len(words & set(tokenize(evidence))) / len(words)
        if support < MIN_WORD_SUPPORT:
            problems.append(f"only {support:.0%} of its words appear in the cited clauses")
    return problems


def check_record_reply(
    reply: str, records: Iterable[str], known_clauses: Collection[str]
) -> list[str]:
    """Problems with a reply assembled from tool results (``records``, as JSON text)."""
    supported = numbers(" ".join(records))
    amounts = {Decimal(n.replace(",", "")) for n in _MONEY.findall(reply)}
    problems = []
    if amounts - supported:
        missing = ", ".join(map(str, sorted(amounts - supported)))
        problems.append(f"amounts not in any tool result: {missing}")
    unknown = sorted(set(CLAUSE_ID.findall(reply)) - set(known_clauses))
    if unknown:
        problems.append(f"cites {', '.join(unknown)}, which the corpus does not hold")
    return problems
