"""Test orders, order details and the delivery note."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app import orders
from app.agent.brain import Intent, IntentKind
from app.agent.form import FormBrain
from app.agent.orchestrator import Agent
from app.api import views
from app.api.auth import Viewer, require_csrf
from app.db.models import Order, RefundRequest
from app.db.session import session_scope
from app.domain.enums import RefundReason
from app.tools.context import Principal
from app.tools.contracts import ExecuteRefundInput
from app.transactions.executor import execute_refund

if TYPE_CHECKING:
    from app.api.routes import Services

OrderPath = Annotated[str, Path(pattern=r"^ORD-[A-Z0-9-]{1,24}$")]


class NewOrderConfirmation(orders.NewOrder):
    request_key: uuid.UUID  # the same key on a retry finds the order already made


class RefundAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: RefundReason
    opened: bool | None = None
    seal_intact: bool | None = None


def add_routes(
    router: APIRouter,
    services: Services,
    viewer: Callable[..., Viewer],
    customer: Callable[..., Viewer],
) -> None:
    def owned(session: Session, who: Viewer, number: str) -> Order:
        """A reviewer sees every order of the workspace, a customer only their own."""
        account = who.account_id if who.role == "CUSTOMER" else None
        order = orders.find_order(session, who.workspace_id, number, account)
        if order is None:
            raise HTTPException(404, "no such order")
        return order

    def test_order(session: Session, who: Viewer, number: str) -> Order:
        if not number.startswith(orders.TEST_ORDER_PREFIXES):
            raise HTTPException(403, "this screen only works on test orders")
        return owned(session, who, number)

    @router.post("/test-orders/preview", dependencies=[Depends(require_csrf)])
    def preview_order(
        body: orders.NewOrder, request: Request, who: Viewer = Depends(customer)
    ) -> dict[str, Any]:
        services.limiter.check(request, "preview", 60)
        with services.factory() as session:
            ref = orders.customer_ref_of(session, _account(who))
        return orders.preview(ref, body)

    @router.post("/test-orders", dependencies=[Depends(require_csrf)])
    def create_order(
        body: NewOrderConfirmation, request: Request, who: Viewer = Depends(customer)
    ) -> dict[str, Any]:
        services.limiter.check(request, "orders", 20)
        try:
            with session_scope(services.factory) as session:
                number, created = orders.create(
                    session, who.workspace_id, _account(who), body, body.request_key
                )
        except orders.OrderError as exc:
            raise HTTPException(exc.status, str(exc)) from exc
        return {"order_number": number, "created": created}

    @router.get("/orders/{order_number}")
    def order_detail(order_number: OrderPath, who: Viewer = Depends(viewer)) -> dict[str, Any]:
        with services.factory() as session:
            return orders.detail(session, owned(session, who, order_number))

    @router.put("/orders/{order_number}/note", dependencies=[Depends(require_csrf)])
    def save_note(
        order_number: OrderPath,
        body: orders.NewNote,
        request: Request,
        who: Viewer = Depends(customer),
    ) -> dict[str, str]:
        services.limiter.check(request, "note", 20)
        with session_scope(services.factory) as session:
            orders.set_note(session, owned(session, who, order_number), _account(who), body.note)
        return {"note": body.note}

    @router.post("/orders/{order_number}/eligibility-preview", dependencies=[Depends(require_csrf)])
    def eligibility_preview(
        order_number: OrderPath,
        body: orders.EligibilityQuestion,
        request: Request,
        who: Viewer = Depends(customer),
    ) -> dict[str, Any]:
        services.limiter.check(request, "preview", 60)
        with services.factory() as session:  # never committed: a preview changes nothing
            return orders.preview_eligibility(session, owned(session, who, order_number), body)

    @router.post("/test-orders/{order_number}/refund-request", dependencies=[Depends(require_csrf)])
    def request_refund(
        order_number: OrderPath,
        body: RefundAsk,
        request: Request,
        who: Viewer = Depends(customer),
    ) -> dict[str, Any]:
        """The customer's confirmation. It puts a quote up for a reviewer; no money moves."""
        services.limiter.check(request, "chat", 20)
        with services.factory() as session:
            test_order(session, who, order_number)
        intent = Intent(
            kind=IntentKind.REFUND_REQUEST,
            order_number=order_number,
            reason=body.reason,
            opened=body.opened,
            seal_intact=body.seal_intact,
        )
        phrase = body.reason.value.replace("_", " ").lower()
        message = f"Refund request from the test-order screen: {order_number}, {phrase}."
        if who.session_id is None:
            raise HTTPException(403, "no conversation")
        result = Agent(services.factory, lambda: FormBrain(intent)).handle(who.session_id, message)
        with services.factory() as session:
            return views.chat_reply(
                session,
                {
                    "reply": result.reply,
                    "case_id": str(result.case_id),
                    "decision": result.decision,
                    "quote_id": str(result.quote_id) if result.quote_id else None,
                    "amount": result.amount,
                    "citations": list(result.citations),
                },
                result.case_state,
            )

    @router.post(
        "/test-orders/{order_number}/refunds/{quote_id}/retry",
        dependencies=[Depends(require_csrf)],
    )
    def retry_refund(
        order_number: OrderPath,
        quote_id: uuid.UUID,
        request: Request,
        who: Viewer = Depends(customer),
    ) -> dict[str, Any]:
        """Send the execution again. The refund's idempotency key makes a repeat harmless:
        an executed refund is reported, not paid a second time."""
        services.limiter.check(request, "retry", 20)
        with services.factory() as session:
            order = test_order(session, who, order_number)
            quote = session.get(RefundRequest, quote_id)
            if quote is None or quote.order_id != order.id:
                raise HTTPException(404, "no such refund on this order")
        result = execute_refund(
            services.factory,
            Principal(who.workspace_id, _account(who), session_id=who.session_id),
            ExecuteRefundInput(quote_id=quote_id),
        )
        with services.factory() as session:
            payments = orders.provider_payments(session, who.workspace_id, quote_id)
        return {**result.model_dump(mode="json"), "provider_payments": payments}


def _account(who: Viewer) -> uuid.UUID:
    if who.account_id is None:  # the customer dependency has already checked
        raise HTTPException(403, "only a customer can do this")
    return who.account_id
