"""The test-order screen's refund request, run through the same agent turn as a chat message.

The facts come from a validated form, so there is nothing to interpret and no model is
called. Everything after that is identical: the tools, the rules, the quote, the case, the
trace and the conversation history.
"""

from __future__ import annotations

from app.agent.brain import Intent, PolicyAnswer, Task, Tools, Usage


class FormBrain:
    name = "order-form"

    def __init__(self, intent: Intent) -> None:
        self.usage = Usage()
        self._intent = intent

    def extract(self, message: str, slots: dict[str, object]) -> Intent:
        return self._intent

    def act(self, task: Task, tools: Tools) -> None:
        if tools("lookup_order", {"order_number": task.order_number}).get("found"):
            tools("check_eligibility", {"items": []})  # the whole order

    def answer(self, question: str, clauses: list[tuple[str, str]]) -> PolicyAnswer:
        return PolicyAnswer(answerable=False)
