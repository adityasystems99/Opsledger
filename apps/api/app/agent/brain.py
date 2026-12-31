"""What a language model is allowed to do here: understand a message, choose tool calls,
and draft a policy answer. It never supplies an amount, an identity or an approval.

``Brain`` has two implementations: ``GroqBrain`` (a real model) and ``OfflineBrain``
(keyword rules, used when no API key is configured and by the deterministic tests).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import RefundMethod, RefundReason

# Model planning steps in one turn, and tool calls the server will run in one turn.
MAX_AGENT_STEPS = 4
MAX_TOOL_CALLS = 4


class IntentKind(StrEnum):
    REFUND_REQUEST = "REFUND_REQUEST"
    ORDER_STATUS = "ORDER_STATUS"
    POLICY_QUESTION = "POLICY_QUESTION"
    OTHER = "OTHER"


class Intent(BaseModel):
    """Typed facts taken from one customer message. Unknown keys are dropped."""

    model_config = ConfigDict(extra="ignore")

    kind: IntentKind = IntentKind.OTHER
    order_number: str | None = Field(default=None, pattern=r"^ORD-[A-Z0-9-]{1,24}$")
    reason: RefundReason | None = None
    item_text: str | None = Field(default=None, max_length=200)
    refund_method: RefundMethod | None = None
    opened: bool | None = None
    seal_intact: bool | None = None
    claims_approval: bool = False
    demands_amount: bool = False


class PolicyAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")

    answerable: bool
    answer: str = ""
    clause_ids: list[str] = []


@dataclass
class Usage:
    model_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0


class Tools(Protocol):
    def __call__(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]: ...


class BrainUnavailable(Exception):
    """The model could not be reached or gave nothing usable."""


@dataclass
class Task:
    """The only view of the conversation the planning step gets: typed fields."""

    order_number: str
    reason: str
    item_texts: list[str] = field(default_factory=list)  # newest last
    refund_method: str | None = None


class Brain(Protocol):
    name: str
    usage: Usage

    def extract(self, message: str, slots: dict[str, Any]) -> Intent: ...

    def act(self, task: Task, tools: Tools) -> None:
        """Look the order up and check eligibility, using ``tools``."""

    def answer(self, question: str, clauses: list[tuple[str, str]]) -> PolicyAnswer: ...
