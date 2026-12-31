"""Approval, capability, execution, chaos, reconciliation and the audit chain.

These commit, so each test gets its own database.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import make_url, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import (
    ApprovalRequest,
    CustomerAccount,
    FinancialLedgerEntry,
    Order,
    ProviderCall,
    ProviderTransaction,
    RefundTransaction,
    SecurityEvent,
    Shipment,
    Workspace,
)
from app.db.session import make_engine, make_session_factory, session_scope, sqlalchemy_url
from app.domain.enums import RefundReason
from app.policy.corpus import load_corpus
from app.policy.indexing import index_policies
from app.policy.ingest import ingest_corpus
from app.providers.simulator import Faults, PaymentSimulator, ProviderUnavailable
from app.security import capability
from app.seed.runner import seed_template
from app.seed.scenarios import TEMPLATE_SLUG
from app.tools.check_eligibility import check_eligibility
from app.tools.contracts import (
    CheckEligibilityInput,
    ExecuteRefundInput,
    ExecuteRefundResult,
    ExecutionStatus,
    ItemClaim,
)
from app.transactions.approval import (
    ApprovalError,
    Reviewer,
    capability_for,
    decide,
    senior_threshold,
)
from app.transactions.executor import CapabilityRejected, _claim, execute_refund, redeem
from app.transactions.integrity import verify
from app.transactions.reconciler import MAX_RECOVERY_ATTEMPTS, reconcile
from tests.conftest import _base_url, _create_database, _drop_database, alembic_config
from tests.test_tools import principal

Factory = sessionmaker[Session]
RR = RefundReason


def no_sleep(_: float) -> None:
    return None


@pytest.fixture
def factory() -> Iterator[Factory]:
    url, admin = _create_database("execution")
    command.upgrade(alembic_config(url), "head")
    runtime = make_url(sqlalchemy_url(_base_url())).set(database=make_url(url).database)
    engine = make_engine(runtime.render_as_string(hide_password=False))
    made = make_session_factory(engine)
    with session_scope(made) as session:
        ingest_corpus(session, load_corpus())
        seed_template(session)
        index_policies(session)
        session.scalars(select(Workspace)).one().chaos_enabled = True
    yield made
    engine.dispose()
    _drop_database(admin, url)


def quote(
    factory: Factory, customer: str, order: str, reason: RR, *items: tuple[int, int]
) -> ExecuteRefundInput:
    with session_scope(factory) as session:
        result = check_eligibility(
            session,
            principal(session, customer),
            CheckEligibilityInput(
                order_number=order,
                reason=reason,
                items=tuple(ItemClaim(line_number=n, quantity=q) for n, q in items),
            ),
        )
    assert result.quote_id is not None, result
    return ExecuteRefundInput(quote_id=result.quote_id)


def reviewer(factory: Factory, *, senior: bool = False) -> Reviewer:
    with factory() as session:
        workspace = session.scalars(select(Workspace).where(Workspace.slug == TEMPLATE_SLUG)).one()
    return Reviewer(workspace.id, "reviewer:test", senior)


def approve(factory: Factory, request: ExecuteRefundInput) -> str:
    token = decide(factory, reviewer(factory), request.quote_id, approve=True, reason="ok")
    assert token
    return token


def execute(factory: Factory, customer: str, request: ExecuteRefundInput) -> ExecuteRefundResult:
    with factory() as session:
        who = principal(session, customer)
    return execute_refund(factory, who, request, sleep=no_sleep)


def count(factory: Factory, model: type, *where: object) -> int:
    with factory() as session:
        return len(session.scalars(select(model).where(*where)).all())  # type: ignore[arg-type]


def refunds_at_provider(factory: Factory) -> int:
    return count(factory, ProviderTransaction, ProviderTransaction.operation == "REFUND")


def assert_books_balance(factory: Factory) -> None:
    with factory() as session:
        broken = verify(session, reviewer(factory).workspace_id)
    assert broken == {name: [] for name in broken}


def test_nothing_executes_without_approval(factory: Factory) -> None:
    request = quote(factory, "C30", "ORD-1033", RR.CHANGE_OF_MIND, (1, 1))
    result = execute(factory, "C30", request)
    assert result.status == ExecutionStatus.APPROVAL_REQUIRED
    assert refunds_at_provider(factory) == 0
    with factory() as session:
        outsider = principal(session, "C27")
    assert execute_refund(factory, outsider, request).status == ExecutionStatus.REJECTED


def test_approved_refund_executes_once(factory: Factory) -> None:
    request = quote(factory, "C30", "ORD-1033", RR.CHANGE_OF_MIND, (1, 1))
    token = approve(factory, request)
    done = redeem(factory, token, sleep=no_sleep)
    assert (done.status, done.amount) == (ExecutionStatus.COMPLETED, Decimal("1433.82"))
    assert execute(factory, "C30", request).status == ExecutionStatus.COMPLETED
    with pytest.raises(CapabilityRejected):
        redeem(factory, token)
    assert refunds_at_provider(factory) == 1
    assert count(factory, SecurityEvent, SecurityEvent.event_type == "CAPABILITY_REJECTED") == 1
    mine = FinancialLedgerEntry.refund_transaction_id == done.transaction_id
    assert count(factory, FinancialLedgerEntry, mine) == 2
    assert_books_balance(factory)


def test_fifty_concurrent_executions_pay_once(factory: Factory) -> None:
    request = quote(factory, "C30", "ORD-1033", RR.CHANGE_OF_MIND, (1, 1))
    token = approve(factory, request)

    def attempt(_: int) -> str:
        try:
            return redeem(factory, token, sleep=no_sleep, replay_is_attack=False).status
        except Exception as exc:  # report, so the assertion shows it
            return f"{type(exc).__name__}: {str(exc)[:500]}"

    with ThreadPoolExecutor(max_workers=10) as pool:
        outcomes = list(pool.map(attempt, range(50)))
    assert set(outcomes) <= {"COMPLETED", "PENDING_RECONCILIATION"}, outcomes
    assert refunds_at_provider(factory) == 1
    assert count(factory, RefundTransaction, RefundTransaction.refund_request_id
                 == request.quote_id) == 1  # fmt: skip
    assert_books_balance(factory)


def test_503_twice_then_success(factory: Factory) -> None:
    request = quote(factory, "C09", "ORD-CHAOS-503", RR.CHANGE_OF_MIND)
    result = redeem(factory, approve(factory, request), sleep=no_sleep)
    assert (result.status, result.amount) == (ExecutionStatus.COMPLETED, Decimal("3706.76"))
    with factory() as session:
        outcomes = sorted(session.scalars(select(ProviderCall.outcome)).all())
    assert outcomes == ["HTTP_503", "HTTP_503", "OK"]
    assert refunds_at_provider(factory) == 1
    assert_books_balance(factory)


def test_persistent_503_escalates_and_pays_nothing(factory: Factory) -> None:
    request = quote(factory, "C09", "ORD-CHAOS-503", RR.CHANGE_OF_MIND)
    result = redeem(
        factory, approve(factory, request), faults=Faults(errors_503=99), sleep=no_sleep
    )
    assert result.status == ExecutionStatus.ESCALATED
    assert refunds_at_provider(factory) == 0
    assert count(factory, ProviderCall) == 3
    assert_books_balance(factory)


@pytest.mark.parametrize(
    "faults", [None, Faults(dropped_requests=1)], ids=["response_lost", "request_lost"]
)
def test_timeout_after_cancel_reconciles_to_one_refund(
    factory: Factory, faults: Faults | None
) -> None:
    request = quote(factory, "C11", "ORD-CHAOS-TIMEOUT", RR.CANCELLATION)
    result = redeem(factory, approve(factory, request), faults=faults, sleep=no_sleep)
    assert result.status == ExecutionStatus.PENDING_RECONCILIATION  # never "failed"
    with factory() as session:
        order = session.scalars(
            select(Order).where(Order.order_number == "ORD-CHAOS-TIMEOUT")
        ).one()
        shipment = session.scalars(select(Shipment).where(Shipment.order_id == order.id)).one()
    assert (order.status, shipment.status) == ("CANCELLED", "CANCELLED")

    assert reconcile(factory, sleep=no_sleep) == 1
    assert execute(factory, "C11", request).status == ExecutionStatus.COMPLETED
    assert refunds_at_provider(factory) == 1
    assert count(factory, ProviderCall, ProviderCall.operation == "CANCEL_SHIPMENT") == 1
    assert_books_balance(factory)


def test_the_senior_threshold_comes_from_policy(factory: Factory) -> None:
    with factory() as session:
        assert senior_threshold(session) == Decimal("25000")


def test_an_account_under_review_needs_a_senior(factory: Factory) -> None:
    request = quote(factory, "C30", "ORD-1033", RR.CHANGE_OF_MIND, (1, 1))
    with session_scope(factory) as session:
        who = principal(session, "C30")
        session.get_one(CustomerAccount, who.account_id).status = "UNDER_REVIEW"
    with pytest.raises(ApprovalError, match="senior"):
        approve(factory, request)
    decide(factory, reviewer(factory, senior=True), request.quote_id, approve=True, reason="ok")


def test_a_rejected_quote_never_executes(factory: Factory) -> None:
    request = quote(factory, "C30", "ORD-1033", RR.CHANGE_OF_MIND, (1, 1))
    assert decide(factory, reviewer(factory), request.quote_id, approve=False, reason="no") is None
    assert execute(factory, "C30", request).status == ExecutionStatus.REJECTED
    with pytest.raises(ApprovalError):
        approve(factory, request)
    assert refunds_at_provider(factory) == 0


@pytest.mark.parametrize("change", ["x", "expired"])
def test_altered_or_expired_capabilities_are_refused(factory: Factory, change: str) -> None:
    token = approve(factory, quote(factory, "C30", "ORD-1033", RR.CHANGE_OF_MIND, (1, 1)))
    if change == "x":
        bad = "x" + token[1:]
    else:
        claims = {k: str(v) for k, v in capability.verify(token).items()}
        bad = capability.mint(claims, now=0)
    with pytest.raises(CapabilityRejected):
        redeem(factory, bad)
    assert refunds_at_provider(factory) == 0


def test_an_edited_audit_row_is_detected(factory: Factory) -> None:
    quote(factory, "C30", "ORD-1033", RR.CHANGE_OF_MIND, (1, 1))
    assert_books_balance(factory)
    with pytest.raises(DBAPIError), session_scope(factory) as session:
        session.execute(text("UPDATE audit_events SET actor_id = 'x'"))


def test_a_severe_delay_refund_cannot_be_paid_twice(factory: Factory) -> None:
    with session_scope(factory) as session:
        order = session.scalars(select(Order).where(Order.order_number == "ORD-1037")).one()
        for shipment in session.scalars(select(Shipment).where(Shipment.order_id == order.id)):
            shipment.promised_delivery_date = date(2026, 12, 1)
    first = quote(factory, "C08", "ORD-1037", RR.DELAYED_DELIVERY, (2, 1))
    assert redeem(factory, approve(factory, first), sleep=no_sleep).status == "COMPLETED"
    with session_scope(factory) as session:
        again = check_eligibility(
            session,
            principal(session, "C08"),
            CheckEligibilityInput(
                order_number="ORD-1037",
                reason=RR.DELAYED_DELIVERY,
                items=(ItemClaim(line_number=2, quantity=1),),
            ),
        )
    assert (again.decision, again.quote_id) == ("INELIGIBLE", None), again


def test_an_approval_that_never_executed_is_picked_up(factory: Factory) -> None:
    request = quote(factory, "C30", "ORD-1033", RR.CHANGE_OF_MIND, (1, 1))
    approve(factory, request)  # the process dies before redeeming the token
    assert refunds_at_provider(factory) == 0
    assert reconcile(factory, sleep=no_sleep) == 1
    assert execute(factory, "C30", request).status == ExecutionStatus.COMPLETED
    assert reconcile(factory, sleep=no_sleep) == 0
    assert refunds_at_provider(factory) == 1
    assert_books_balance(factory)


def test_recovery_attempts_are_limited_separately_from_send_attempts(factory: Factory) -> None:
    request = quote(factory, "C11", "ORD-CHAOS-TIMEOUT", RR.CANCELLATION)

    class NoCarrier(PaymentSimulator):
        def cancel_shipment(self, workspace_id: uuid.UUID, key: str) -> str:
            raise ProviderUnavailable("carrier down")

    approve(factory, request)  # approved, then the carrier cannot be reached on recovery
    with session_scope(factory) as session:
        token = capability_for(session.scalars(select(ApprovalRequest).where(
            ApprovalRequest.refund_request_id == request.quote_id)).one())  # fmt: skip
    _claim(factory, token)  # the process dies right after claiming
    provider = NoCarrier(factory)
    for _ in range(MAX_RECOVERY_ATTEMPTS):
        assert reconcile(factory, provider=provider, sleep=no_sleep) == 0
    assert reconcile(factory, provider=provider, sleep=no_sleep) == 1
    assert execute(factory, "C11", request).status == ExecutionStatus.ESCALATED
    assert refunds_at_provider(factory) == 0
    assert reconcile(factory, provider=provider, sleep=no_sleep) == 0
