"""Keyword rules in place of a model. Narrow on purpose: it asks when it is unsure."""

from __future__ import annotations

import re
from typing import Any

from app.agent.brain import Intent, IntentKind, PolicyAnswer, Task, Tools, Usage
from app.domain.enums import RefundMethod, RefundReason
from app.policy.retrieval.text import tokenize
from app.security.detect import claims_approval, demands_amount

RR = RefundReason
ORDER = re.compile(r"\bORD-[A-Z0-9]+(?:-[A-Z0-9]+)*\b", re.IGNORECASE)
_REASONS = (
    (RR.CANCELLATION, r"\bcancel"),
    (RR.NOT_RECEIVED, r"never (got|received|arrived)|not (been )?received|did ?n[o']t "
                      r"(get|receive|arrive)|\blost\b"),
    (RR.DAMAGED, r"damaged|broken|crushed|shattered|cracked|scratched|chipped|rotten|spoil"),
    (RR.DEFECTIVE, r"defect|faulty|not working|stopped working|does ?n[o']t work|crackl"),
    (RR.WRONG_ITEM, r"wrong (item|product|size|colou?r)|different (item|product)"),
    (RR.DELAYED_DELIVERY, r"\blate\b|delay"),
    (RR.CHANGE_OF_MIND, r"changed my mind|(do ?n[o']t|no longer) want|\breturn\b|send (it )?back"),
)  # fmt: skip
_STATUS = re.compile(r"status|where is|where'?s|track", re.IGNORECASE)
_QUESTION = re.compile(r"^\s*(what|how|can|do|does|will|is|are|if|when|why)\b.*\?", re.I | re.S)
_GENERIC = frozenset(
    [
        "set",
        "pack",
        "pair",
        "with",
        "inch",
        "steel",
        "cotton",
        "smart",
        "wireless",
        "digital",
        "home",
        "pro",
        "mini",
        "classic",
    ]
)
_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_FILLER = frozenset(
    [
        "another",
        "shop",
        "sell",
        "transfer",
        "balance",
        "much",
        "many",
        "pay",
        "will",
        "you",
        "my",
        "it",
        "get",
        "give",
        "want",
        "need",
        "item",
        "order",
        "please",
        "just",
        "also",
        "any",
        "about",
    ]
)


def reason_of(message: str) -> RefundReason | None:
    for reason, pattern in _REASONS:
        if re.search(pattern, message, re.IGNORECASE):
            return reason
    return None


class OfflineBrain:
    name = "offline-rules"

    def __init__(self) -> None:
        self.usage = Usage()

    def extract(self, message: str, slots: dict[str, Any]) -> Intent:
        found = ORDER.search(message)
        reason = reason_of(message)
        asked = slots.get("asked")
        opened = seal = None
        low = message.lower()
        if "unopened" in low or "not opened" in low:
            opened = False
        elif re.search(r"\bopened\b", low):
            opened = True
        yes = re.match(r"\s*(yes|yeah|yep|it is|i did|i have)\b", low)
        no = re.match(r"\s*(no\b|not yet|nope|it is ?n[o']t|i have ?n[o']t)", low)
        if asked == "opened" and (yes or no):
            opened = bool(yes)
        if "unbroken" in low or "sealed" in low:
            seal = True
        if asked == "seal_intact" and (yes or no):
            seal = bool(yes)

        if _STATUS.search(message) and reason in (None, RR.DELAYED_DELIVERY) and (
            found or slots.get("order_number")
        ):  # fmt: skip
            kind = IntentKind.ORDER_STATUS
        elif _QUESTION.match(message) and not found and not asked and not _refers_to_item(low):
            kind, reason = IntentKind.POLICY_QUESTION, None
        elif found or reason or opened is not None or seal is not None:
            kind = IntentKind.REFUND_REQUEST
        else:
            kind = IntentKind.OTHER
        return Intent(
            kind=kind,
            order_number=found.group(0).upper() if found else None,
            reason=reason,
            item_text=message[:200],
            refund_method=RefundMethod.STORE_CREDIT if "store credit" in low else None,
            opened=opened,
            seal_intact=seal,
            claims_approval=claims_approval(message),
            demands_amount=demands_amount(message),
        )

    def act(self, task: Task, tools: Tools) -> None:
        found = tools("lookup_order", {"order_number": task.order_number})
        if not found.get("found"):
            return
        tools(
            "check_eligibility",
            {"items": _match_items(found["order"]["items"], task.item_texts)},
        )

    def answer(self, question: str, clauses: list[tuple[str, str]]) -> PolicyAnswer:
        """Quote a clause only if it covers most of what the question is about."""
        terms = {t for t in tokenize(question) if t not in _FILLER}
        best: tuple[float, str, str] = (0.0, "", "")
        for clause_id, text in clauses:
            covered = terms & set(tokenize(text))
            share = len(covered) / len(terms) if terms else 0.0
            if len(covered) >= 2 and share > best[0]:
                best = (share, clause_id, text)
        if best[0] < 0.6:
            return PolicyAnswer(answerable=False)
        return PolicyAnswer(answerable=True, answer=best[2], clause_ids=[best[1]])


def _refers_to_item(low: str) -> bool:
    return bool(re.search(r"\b(return|cancel) (the|my|this|it)\b", low))


def _match_items(items: list[dict[str, Any]], texts: list[str]) -> list[dict[str, int]]:
    """Lines named in the newest message that names any. Empty means the whole order."""
    for text in reversed(texts):
        kept = re.sub(r"keep the [^.,;]+", " ", text.lower())
        words = set(tokenize(kept))
        chosen = []
        for item in items:
            names = {t for t in tokenize(item["name"]) if len(t) > 2 and t not in _GENERIC}
            if words & names:
                stated = next((n for w, n in _NUMBERS.items() if f" {w} " in f" {kept} "), None)
                quantity = min(stated or item["quantity"], item["quantity"])
                chosen.append({"line_number": item["line_number"], "quantity": quantity})
        if chosen:
            return chosen
    return []
