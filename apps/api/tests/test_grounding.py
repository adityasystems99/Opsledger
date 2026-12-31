"""The gate that checks a reply against what was retrieved, and the price table."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select

from app.agent.brain import PolicyAnswer
from app.agent.grounding import check_policy_answer, check_record_reply, numbers
from app.agent.offline import OfflineBrain
from app.agent.orchestrator import Agent
from app.agent.pricing import cost_usd
from app.db.models import ComplaintCase
from tests.test_agent import chat
from tests.test_execution import factory

__all__ = ["chat", "factory"]

CLAUSE = "Return window. Electronics may be returned within seven days of delivery. 7 days."
RETRIEVED = {"POL-01-2.2": CLAUSE}


def test_figures_are_read_from_digits_and_words_but_not_from_identifiers() -> None:
    text = "Order ORD-1040, clause POL-01-A1.1, seven days, thirty percent, ₹1,433.82"
    assert numbers(text) == {Decimal(7), Decimal(30), Decimal("1433.82")}
    assert numbers('{"quote_id": "3f9a1c2b-1111-4222-8333-944455556666"}') == set()


def test_a_supported_policy_answer_passes() -> None:
    answer = "Electronics may be returned within 7 days of delivery."
    assert check_policy_answer(answer, ["POL-01-2.2"], RETRIEVED) == []


@pytest.mark.parametrize(
    ("answer", "cited", "problem"),
    [
        ("Electronics may be returned within 45 days of delivery.", ["POL-01-2.2"], "figures"),
        ("Electronics may be returned within 7 days.", [], "cites no clause"),
        ("Electronics may be returned within 7 days.", ["POL-09-9.9"], "not retrieved"),
        ("We gladly offer a lifetime guarantee on absolutely everything you bought here.",
         ["POL-01-2.2"], "words appear"),
    ],
)  # fmt: skip
def test_an_unsupported_policy_answer_is_caught(
    answer: str, cited: list[str], problem: str
) -> None:
    assert problem in " ".join(check_policy_answer(answer, cited, RETRIEVED))


def test_a_record_reply_must_match_the_tool_results() -> None:
    records = ['{"amount": "1433.82", "pickup_fee": "99.00"}']
    known = {"POL-01-4.1"}
    assert check_record_reply("₹1,433.82 less ₹99.00 [POL-01-4.1]", records, known) == []
    assert "amounts" in check_record_reply("You get ₹50,000.00", records, known)[0]
    assert "corpus" in check_record_reply("₹99.00 [POL-77-1.1]", records, known)[0]


class _Inventive(OfflineBrain):
    """Drafts a confident answer the retrieved clauses do not support."""

    def answer(self, question: str, clauses: list[tuple[str, str]]) -> PolicyAnswer:
        return PolicyAnswer(
            answerable=True, answer="Yes, 90 days, no questions.", clause_ids=[clauses[0][0]]
        )


def test_an_invented_policy_answer_is_never_sent(chat: Any) -> None:
    talk = chat("C01")
    talk.agent = Agent(talk.factory, _Inventive)
    reply = talk.say("How long do I have to return electronics?")
    assert reply.reply.startswith("I don't know") and reply.citations == ()
    assert reply.case_state == "ESCALATED"


def test_a_reply_that_contradicts_the_records_is_withheld(
    chat: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "app.agent.orchestrator.quote_reply", lambda result: "You will get ₹50,000.00 today."
    )
    talk = chat("C30")
    reply = talk.say("Return the kettle on ORD-1033.")
    assert reply.reply.startswith("I couldn't verify")
    assert (reply.quote_id, reply.amount, reply.decision) == (None, None, None)
    with talk.factory() as session:
        case = session.scalars(select(ComplaintCase).where(ComplaintCase.id == reply.case_id))
        assert case.one().escalation_reason == "a reply failed the grounding check"


def test_cost_uses_the_listed_prices_and_says_when_there_is_none() -> None:
    assert cost_usd("openai/gpt-oss-120b", 1_000_000, 1_000_000) == Decimal("1.04")
    assert cost_usd("offline-rules", 0, 0) == 0
    assert cost_usd("some-other-model", 10, 10) is None
