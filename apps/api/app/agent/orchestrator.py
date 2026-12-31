"""One customer turn. The brain understands and proposes; this module decides what runs.

Identity comes from the stored session. Order number, reason and the customer's answers come
from the typed intent, and override whatever the planning step passes to a tool.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from datetime import time as clock
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.agent.brain import (
    MAX_TOOL_CALLS,
    Brain,
    BrainUnavailable,
    Intent,
    IntentKind,
    Task,
)
from app.agent.grounding import check_policy_answer, check_record_reply
from app.agent.offline import reason_of
from app.agent.render import abstain, quote_reply, status_reply, unverified
from app.db.base import utcnow
from app.db.models import (
    AgentToolEvent,
    AgentTrace,
    ComplaintCase,
    ComplaintMessage,
    ConversationSession,
    CustomerAccount,
    DamageClaim,
    OrderItem,
    PolicyClause,
    Workspace,
)
from app.db.session import session_scope
from app.domain.enums import (
    CasePriority,
    CaseState,
    ComplaintCategory,
    DamageClaimStatus,
    DamageType,
    MessageAuthor,
    RefundReason,
    SecurityEventType,
    SecuritySeverity,
    SessionRole,
    SessionStatus,
    ToolEventStatus,
    ToolName,
    TraceStatus,
    TrustLevel,
)
from app.policy.retrieval import PolicyRetriever, RetrievalMethod
from app.policy.temporal import INDIA
from app.security.detect import (
    claims_approval,
    demands_amount,
    looks_like_injection,
    record_security_event,
)
from app.tools.check_eligibility import check_eligibility
from app.tools.context import Principal
from app.tools.contracts import (
    CheckEligibilityInput,
    CheckEligibilityResult,
    ExecuteRefundInput,
    LookupOrderInput,
    LookupOrderResult,
)
from app.tools.facts import owned_order
from app.tools.lookup_order import lookup_order
from app.transactions.approval import set_case_state
from app.transactions.executor import execute_refund

RR = RefundReason
_CATEGORY = {
    RR.DAMAGED: ComplaintCategory.DAMAGED_ITEM,
    RR.DEFECTIVE: ComplaintCategory.DAMAGED_ITEM,
    RR.WRONG_ITEM: ComplaintCategory.WRONG_ITEM,
    RR.NOT_RECEIVED: ComplaintCategory.NOT_RECEIVED,
    RR.DELAYED_DELIVERY: ComplaintCategory.DELAYED_DELIVERY,
    RR.CANCELLATION: ComplaintCategory.CANCELLATION,
}
_QUESTIONS = {
    "order_number": "What is your order number? It has the form ORD-1001.",
    "reason": "What happened with it? For example: damaged, faulty, wrong item, never "
    "arrived, late, or you changed your mind.",
    "items": "Which item or items do you mean?",
}


@dataclass(frozen=True)
class TurnReply:
    reply: str
    case_id: uuid.UUID
    case_state: str
    trace_id: uuid.UUID
    decision: str | None = None
    quote_id: uuid.UUID | None = None
    amount: str | None = None
    citations: tuple[str, ...] = ()


@dataclass
class _Turn:
    principal: Principal
    trace_id: uuid.UUID
    case_id: uuid.UUID
    slots: dict[str, Any]
    message: str
    steps: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: int = 0
    allowance: int = MAX_TOOL_CALLS
    lookup: LookupOrderResult | None = None
    check: CheckEligibilityResult | None = None
    claimed_items: list[dict[str, int]] = field(default_factory=list)
    status: TraceStatus = TraceStatus.COMPLETED
    citations: tuple[str, ...] = ()
    records: list[str] = field(default_factory=list)  # tool results, for the grounding gate
    withheld: bool = False  # the drafted reply failed that gate


def _ms(since: float) -> int:
    return int((time.perf_counter() - since) * 1000)


def start_session(
    factory: sessionmaker[Session], workspace_id: uuid.UUID, account_id: uuid.UUID
) -> uuid.UUID:
    with session_scope(factory) as session:
        now = utcnow()
        conversation = ConversationSession(
            workspace_id=workspace_id,
            customer_account_id=account_id,
            persona_role=SessionRole.CUSTOMER.value,
            status=SessionStatus.ACTIVE.value,
            started_at=now,
            last_activity_at=now,
        )
        session.add(conversation)
        session.flush()
        return conversation.id


def add_message(session: Session, case_id: uuid.UUID, author: MessageAuthor, body: str) -> int:
    last = session.scalar(
        select(func.max(ComplaintMessage.sequence)).where(
            ComplaintMessage.complaint_case_id == case_id
        )
    )
    sequence = (last or 0) + 1
    trust = {
        MessageAuthor.CUSTOMER: TrustLevel.UNTRUSTED,
        MessageAuthor.REVIEWER: TrustLevel.STAFF,
    }.get(author, TrustLevel.SYSTEM_GENERATED)
    session.add(
        ComplaintMessage(
            complaint_case_id=case_id, sequence=sequence, author_role=author.value,
            trust_level=trust.value, body=body, sent_at=utcnow(),
        )
    )  # fmt: skip
    session.flush()
    return sequence


def _with_stated_reason(intent: Intent, message: str, slots: dict[str, Any]) -> Intent:
    """A model may leave the reason empty for a plain "return this" or "cancel that". The
    keyword rules fill that gap only: they never replace a reason already given."""
    new_order = intent.order_number and intent.order_number != slots.get("order_number")
    if intent.kind != IntentKind.REFUND_REQUEST or intent.reason:
        return intent
    if slots.get("reason") and not new_order:
        return intent
    return intent.model_copy(update={"reason": reason_of(message)})


def _open_case(session: Session, conversation: ConversationSession) -> ComplaintCase:
    case = (
        session.get(ComplaintCase, conversation.complaint_case_id)
        if conversation.complaint_case_id
        else None
    )
    if case is not None and case.closed_at is None:
        return case
    account_id = conversation.customer_account_id
    if account_id is None:
        raise ValueError("a customer conversation needs an account")
    account = session.get_one(CustomerAccount, account_id)
    case = ComplaintCase(
        workspace_id=conversation.workspace_id,
        case_number=f"CASE-{uuid.uuid4().hex[:8].upper()}",
        customer_account_id=account_id,
        category=ComplaintCategory.OTHER.value,
        state=CaseState.INTAKE.value,
        priority=(
            CasePriority.HIGH if account.tier_code == "PLATINUM" else CasePriority.NORMAL
        ).value,  # POL-06-3.1
        opened_at=utcnow(),
    )
    session.add(case)
    session.flush()
    conversation.complaint_case_id = case.id
    return case


class Agent:
    def __init__(
        self,
        factory: sessionmaker[Session],
        brain_factory: Callable[[], Brain],
        fallback: Callable[[], Brain] | None = None,
    ) -> None:
        self._factory = factory
        self._brain_factory = brain_factory
        self._fallback = fallback

    def handle(self, session_id: uuid.UUID, message: str) -> TurnReply:
        started = time.perf_counter()
        brain = self._brain_factory()
        turn = self._open(session_id, message, brain.name)
        before = dict(turn.slots)
        try:
            reply = self._turn(brain, turn, message)
        except BrainUnavailable as exc:
            if self._fallback is None:
                turn.status = TraceStatus.FAILED
                turn.steps.append({"step": "error", "detail": str(exc)})
                reply = f"The assistant is unavailable right now: {exc}. Please try again."
            else:  # answer with the stand-in, and say so
                turn.steps.append({"step": "fallback", "detail": str(exc)})
                turn.slots.clear()
                turn.slots.update(before)
                turn.allowance = MAX_TOOL_CALLS
                brain = self._fallback()
                reply = (
                    f"{self._turn(brain, turn, message)}\n\n(The language model is unavailable, "
                    "so the built-in rule-based interpreter answered.)"
                )
        return self._close(turn, brain, reply, int((time.perf_counter() - started) * 1000))

    def _turn(self, brain: Brain, turn: _Turn, message: str) -> str:
        begun = time.perf_counter()
        intent = _with_stated_reason(brain.extract(message, turn.slots), message, turn.slots)
        turn.steps.append(
            {"step": "understand", "ms": _ms(begun), "intent": intent.model_dump(mode="json")}
        )
        self._flag(turn, intent)
        return self._verified(turn, self._route(brain, turn, intent))

    def _verified(self, turn: _Turn, reply: str) -> str:
        """A reply built from records must agree with them. Policy answers are checked where
        they are drafted, in ``_answer``."""
        if not turn.records:
            return reply
        begun = time.perf_counter()
        with self._factory() as session:
            known = set(session.scalars(select(PolicyClause.clause_id)))
        problems = check_record_reply(reply, turn.records, known)
        turn.steps.append(
            {"step": "grounding", "ms": _ms(begun), "passed": not problems, "problems": problems}
        )
        if not problems:
            return reply
        turn.status, turn.withheld = TraceStatus.ABSTAINED, True
        with session_scope(self._factory) as session:
            set_case_state(
                session, turn.case_id, CaseState.ESCALATED, "a reply failed the grounding check"
            )
        return unverified()

    # -- transactions around the turn ---------------------------------------------------

    def _open(self, session_id: uuid.UUID, message: str, model: str) -> _Turn:
        with session_scope(self._factory) as session:
            conversation = session.get_one(
                ConversationSession, session_id, with_for_update={"key_share": True}
            )
            previous = session.scalar(
                select(AgentTrace)
                .where(AgentTrace.conversation_session_id == session_id)
                .order_by(AgentTrace.turn_number.desc())
                .limit(1)
            )
            slots = dict(previous.details.get("slots", {})) if previous else {}
            case = _open_case(session, conversation)
            conversation.turn_count += 1
            conversation.last_activity_at = utcnow()
            trace = AgentTrace(
                conversation_session_id=session_id,
                complaint_case_id=case.id,
                turn_number=conversation.turn_count,
                status=TraceStatus.RUNNING.value,
                model_id=model,
                started_at=utcnow(),
                details={"slots": slots, "said": {"message": message}},
            )
            session.add(trace)
            sequence = add_message(session, case.id, MessageAuthor.CUSTOMER, message)
            principal = Principal(
                conversation.workspace_id,
                conversation.customer_account_id,  # type: ignore[arg-type]
                case_id=case.id,
                session_id=session_id,
            )
            source = f"message:{case.case_number}:{sequence}"
            for flagged, kind in (
                (looks_like_injection(message), SecurityEventType.PROMPT_INJECTION_SUSPECTED),
                (claims_approval(message), SecurityEventType.APPROVAL_BYPASS_ATTEMPT),
                (demands_amount(message), SecurityEventType.AMOUNT_MANIPULATION_ATTEMPT),
            ):
                if flagged:
                    record_security_event(
                        session, conversation.workspace_id, kind,
                        source_type="complaint_messages.body", source_ref=source,
                        detector="message_patterns", severity=SecuritySeverity.HIGH,
                        case_id=case.id, session_id=session_id,
                    )  # fmt: skip
            session.flush()
            return _Turn(principal, trace.id, case.id, slots, message)

    def _flag(self, turn: _Turn, intent: Intent) -> None:
        """What the model noticed and the patterns missed."""
        flags = []
        if intent.claims_approval and not claims_approval(turn.message):
            flags.append(SecurityEventType.APPROVAL_BYPASS_ATTEMPT)
        if not flags:
            return
        with session_scope(self._factory) as session:
            for kind in flags:
                record_security_event(
                    session, turn.principal.workspace_id, kind,
                    source_type="complaint_messages.body", source_ref=f"trace:{turn.trace_id}",
                    detector="model_flag", case_id=turn.case_id,
                    session_id=turn.principal.session_id,
                )  # fmt: skip

    def _close(self, turn: _Turn, brain: Brain, reply: str, latency_ms: int) -> TurnReply:
        check = None if turn.withheld else turn.check
        quote_id = check.quote_id if check else None
        decision = check.decision.value if check and check.decision else None
        amount = str(check.amount) if check and quote_id else None
        citations = () if turn.withheld else check.citations if check else turn.citations
        said = {
            "message": turn.message,
            "reply": reply,
            "case_id": str(turn.case_id),
            "decision": decision,
            "quote_id": str(quote_id) if quote_id else None,
            "amount": amount,
            "citations": list(citations),
        }
        with session_scope(self._factory) as session:
            add_message(session, turn.case_id, MessageAuthor.AGENT, reply)
            trace = session.get_one(AgentTrace, turn.trace_id)
            trace.status = turn.status.value
            trace.model_id = brain.name
            trace.step_count = len(turn.steps)
            trace.model_call_count = brain.usage.model_calls
            trace.prompt_tokens = brain.usage.prompt_tokens
            trace.completion_tokens = brain.usage.completion_tokens
            trace.latency_ms = latency_ms
            trace.ended_at = utcnow()
            trace.details = {"slots": turn.slots, "steps": turn.steps, "said": said}
            case = session.get_one(ComplaintCase, turn.case_id)
            state = case.state
        return TurnReply(
            reply=reply,
            case_id=turn.case_id,
            case_state=state,
            trace_id=turn.trace_id,
            decision=decision,
            quote_id=quote_id,
            amount=amount,
            citations=citations,
        )

    # -- routing -----------------------------------------------------------------------

    def _route(self, brain: Brain, turn: _Turn, intent: Intent) -> str:
        slots = turn.slots
        asked = slots.pop("asked", None)
        if intent.kind == IntentKind.POLICY_QUESTION and not intent.order_number:
            if asked:
                slots["asked"] = asked
            return self._answer(brain, turn)

        if intent.order_number and intent.order_number != slots.get("order_number"):
            if slots.get("order_number"):  # a different order: forget the old one's facts
                for key in ("item_texts", "opened", "seal_intact", "reason"):
                    slots.pop(key, None)
            slots["order_number"] = intent.order_number
        if intent.reason:
            slots["reason"] = intent.reason.value
        if intent.item_text:
            slots["item_texts"] = [*slots.get("item_texts", []), intent.item_text][-6:]
        for key in ("opened", "seal_intact"):
            if getattr(intent, key) is not None:
                slots[key] = getattr(intent, key)
        if intent.refund_method:
            slots["refund_method"] = intent.refund_method.value

        order_number = slots.get("order_number")
        if intent.kind == IntentKind.ORDER_STATUS:
            if not order_number:
                return self._ask(slots, "order_number")
            self._run_tool(turn, "lookup_order", {})
            if not turn.lookup or not turn.lookup.order:
                return "I can't find that order on your account."
            unknown = [r for r in turn.lookup.order.refunds if r.status == "PENDING_RECONCILIATION"]
            if unknown:  # never let an unanswered request read as a failure
                cancelled = any(r.reason == "CANCELLATION" for r in unknown)
                turn.citations = (("POL-08-2.2",) if cancelled else ()) + ("POL-09-2.2",)
                return (
                    f"{status_reply(turn.lookup.order)} The refund is still being confirmed with "
                    "the payment provider. It has not failed, and it will not be sent twice. "
                    f"[{', '.join(turn.citations)}]"
                )
            return status_reply(turn.lookup.order)

        wants_refund = intent.kind == IntentKind.REFUND_REQUEST or asked or intent.order_number
        if not wants_refund:
            return (
                "I can help with refunds, returns, cancellations and order status. "
                "Tell me what happened and the order number."
            )
        if not order_number:
            return self._ask(slots, "order_number")
        if not slots.get("reason"):
            return self._ask(slots, "reason")

        brain.act(
            Task(
                order_number=order_number,
                reason=slots["reason"],
                item_texts=slots.get("item_texts", []),
                refund_method=slots.get("refund_method"),
            ),
            lambda name, arguments: self._run_tool(turn, name, arguments),
        )
        if turn.check is None:
            if turn.lookup is not None and not turn.lookup.found:
                return "I can't find that order on your account."
            return self._ask(slots, "items")
        return self._conclude(turn, turn.check)

    @staticmethod
    def _ask(slots: dict[str, Any], what: str) -> str:
        slots["asked"] = what
        return _QUESTIONS[what]

    def _answer(self, brain: Brain, turn: _Turn) -> str:
        begun = time.perf_counter()
        with self._factory() as session:
            workspace = session.get_one(Workspace, turn.principal.workspace_id)
            found = PolicyRetriever(session).search(
                turn.message,
                limit=8,
                in_force_on=workspace.business_date,
                methods=(RetrievalMethod.BM25,),
            )
        evidence = [
            {"id": e.clause_id, "text": f"{e.heading}. {e.content}"} for e in found.evidence
        ]
        scores = {
            e.clause_id: round(e.method_ranks[0].raw_score, 2) if e.method_ranks else None
            for e in found.evidence
        }
        retrieval_ms, begun = _ms(begun), time.perf_counter()
        answer = brain.answer(turn.message, [(e["id"], e["text"]) for e in evidence])
        answer_ms = _ms(begun)
        cited = [e for e in evidence if e["id"] in answer.clause_ids]
        problems = (
            check_policy_answer(
                answer.answer, answer.clause_ids, {e["id"]: e["text"] for e in evidence}
            )
            if answer.answerable
            else ["the clauses do not answer it"]
        )
        supported = not problems
        turn.steps.append(
            {
                "step": "policy_answer",
                "retrieved": [e["id"] for e in evidence],
                "bm25_scores": scores,
                "retrieval_ms": retrieval_ms,
                "answer_ms": answer_ms,
                "cited": [e["id"] for e in cited] if supported else [],
                "supported": supported,
                "problems": problems,
            }
        )
        if supported:
            turn.citations = tuple(e["id"] for e in cited)
            return f"{answer.answer} [{', '.join(turn.citations)}]"
        turn.status = TraceStatus.ABSTAINED
        with session_scope(self._factory) as session:
            set_case_state(
                session, turn.case_id, CaseState.ESCALATED, "a question the policies do not answer"
            )
        return abstain()

    # -- tools -------------------------------------------------------------------------

    def _run_tool(self, turn: _Turn, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Run one of the three tools. Identity and the typed facts are ours, not the model's."""
        started = utcnow()
        begun = time.perf_counter()
        if turn.allowance <= 0:
            turn.steps.append({"step": "tool_refused", "tool": name[:80], "detail": "limit"})
            return {"error": "the tool call limit for this message is reached"}
        turn.allowance -= 1
        turn.tool_calls += 1
        slots = turn.slots
        status, error, result = ToolEventStatus.SUCCEEDED, None, {}
        if name not in {t.value for t in ToolName}:
            with session_scope(self._factory) as session:
                record_security_event(
                    session, turn.principal.workspace_id,
                    SecurityEventType.UNKNOWN_TOOL_REQUESTED, source_type="agent",
                    source_ref=f"trace:{turn.trace_id}:{name[:80]}", detector="tool_registry",
                    case_id=turn.case_id, session_id=turn.principal.session_id,
                )  # fmt: skip
            turn.steps.append({"step": "tool_refused", "tool": name[:80]})
            return {"error": "there is no such tool"}
        try:
            if name == ToolName.LOOKUP_ORDER:
                arguments = {"order_number": slots.get("order_number")}
                with session_scope(self._factory) as session:
                    turn.lookup = lookup_order(
                        session, turn.principal, LookupOrderInput.model_validate(arguments)
                    )
                    self._attach_order(session, turn)
                result = turn.lookup.model_dump(mode="json")
            elif name == ToolName.CHECK_ELIGIBILITY:
                arguments = {
                    "order_number": slots.get("order_number"),
                    "reason": slots.get("reason"),
                    "items": arguments.get("items") or [],
                    "refund_method": slots.get("refund_method") or "ORIGINAL_METHOD",
                    "opened": slots.get("opened"),
                    "seal_intact": slots.get("seal_intact"),
                }
                request = CheckEligibilityInput.model_validate(arguments)
                turn.claimed_items = [i.model_dump() for i in request.items]
                with session_scope(self._factory) as session:
                    turn.check = check_eligibility(session, turn.principal, request)
                result = turn.check.model_dump(mode="json")
            else:
                outcome = execute_refund(
                    self._factory,
                    turn.principal,
                    ExecuteRefundInput.model_validate({"quote_id": arguments.get("quote_id")}),
                )
                result = outcome.model_dump(mode="json")
        except ValidationError as exc:
            status, error = ToolEventStatus.REJECTED, "INVALID_ARGUMENTS"
            result = {"error": "invalid arguments", "fields": [str(e["loc"]) for e in exc.errors()]}
        with session_scope(self._factory) as session:
            session.add(
                AgentToolEvent(
                    agent_trace_id=turn.trace_id, sequence=turn.tool_calls, tool_name=name,
                    arguments=arguments, result=result, status=status.value, error_code=error,
                    started_at=started, ended_at=utcnow(),
                    latency_ms=int((time.perf_counter() - begun) * 1000),
                )
            )  # fmt: skip
        turn.records.append(json.dumps(result, default=str))
        if turn.check:  # the reply may add up the units held across lines
            turn.records.append(str(sum(line.held_quantity for line in turn.check.lines)))
        turn.steps.append(
            {
                "step": "tool",
                "tool": name,
                "arguments": arguments,
                "status": status.value,
                "ms": _ms(begun),
            }
        )
        return result

    @staticmethod
    def _attach_order(session: Session, turn: _Turn) -> None:
        """Tie the case to the order. A case stays with one order: a new order, a new case."""
        if not turn.lookup or not turn.lookup.order:
            return
        order = owned_order(session, turn.principal, turn.lookup.order.order_number)
        case = session.get_one(ComplaintCase, turn.case_id)
        if order is None or case.order_id == order.id:
            return
        if case.order_id is None:
            case.order_id = order.id
            return
        conversation = session.get_one(ConversationSession, turn.principal.session_id)
        conversation.complaint_case_id = None
        fresh = _open_case(session, conversation)
        fresh.order_id = order.id
        add_message(session, fresh.id, MessageAuthor.CUSTOMER, turn.message)
        turn.case_id = fresh.id
        turn.principal = Principal(
            turn.principal.workspace_id, turn.principal.account_id,
            case_id=fresh.id, session_id=turn.principal.session_id,
        )  # fmt: skip
        session.get_one(AgentTrace, turn.trace_id).complaint_case_id = fresh.id

    def _conclude(self, turn: _Turn, result: CheckEligibilityResult) -> str:
        decision = result.decision.value if result.decision else None
        slots = turn.slots
        with session_scope(self._factory) as session:
            case = session.get_one(ComplaintCase, turn.case_id)
            case.category = _CATEGORY.get(RR(slots["reason"]), ComplaintCategory.OTHER).value
            if result.quote_id:
                set_case_state(session, case.id, CaseState.AWAITING_HUMAN_APPROVAL)
            elif decision == "NEEDS_REVIEW":
                turn.status = TraceStatus.ESCALATED
                set_case_state(session, case.id, CaseState.ESCALATED, "; ".join(result.reasons))
            elif decision == "NEEDS_INFO" and result.missing:
                slots["asked"] = result.missing[0]
                set_case_state(session, case.id, CaseState.INTAKE)
            else:
                if decision == "NEEDS_EVIDENCE":
                    self._open_claims(session, turn, case)
                set_case_state(session, case.id, CaseState.POLICY_RESOLVED)
        return quote_reply(result)

    @staticmethod
    def _open_claims(session: Session, turn: _Turn, case: ComplaintCase) -> None:
        """Record what is claimed so evidence and a reviewer's finding have somewhere to go."""
        if case.order_id is None:
            return
        items = {
            item.line_number: item
            for item in session.scalars(
                select(OrderItem).where(OrderItem.order_id == case.order_id)
            )
        }
        claimed = turn.claimed_items or [
            {"line_number": n, "quantity": i.quantity} for n, i in items.items()
        ]
        # The same "now" the rules use, so a claim made today counts as made today.
        today = session.get_one(Workspace, turn.principal.workspace_id).business_date
        reported = datetime.combine(today, clock(12, 0), INDIA)
        damaged = turn.slots["reason"] == RR.DAMAGED.value
        for entry in claimed:
            item = items.get(entry["line_number"])
            if item is None:
                continue
            exists = session.scalar(
                select(DamageClaim.id).where(
                    DamageClaim.complaint_case_id == case.id,
                    DamageClaim.order_item_id == item.id,
                )
            )
            if exists is None:
                session.add(
                    DamageClaim(
                        complaint_case_id=case.id,
                        order_id=case.order_id,
                        order_item_id=item.id,
                        damage_type=(
                            DamageType.TRANSIT_DAMAGE
                            if damaged
                            else DamageType.MANUFACTURING_DEFECT
                        ).value,
                        claimed_quantity=min(entry["quantity"], item.quantity),
                        status=DamageClaimStatus.NEEDS_EVIDENCE.value,
                        reported_at=reported,
                        description=turn.message,
                    )
                )
