"""Named checks that cases refer to. Each inspects the real database or policy code.

A check returns a short description of what it observed, or raises ``CheckFailed``. Checks
run inside a transaction that is always rolled back.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    Address,
    CustomerAccount,
    Order,
    OrderItem,
    ProductSnapshot,
    Shipment,
    Workspace,
)
from app.domain.enums import ConflictResolution
from app.policy.ingest import load_clauses
from app.policy.retrieval import PolicyRetriever, RetrievalMethod
from app.policy.temporal import (
    INDIA,
    CaseScope,
    PolicyResolver,
    ResolvedPolicy,
    governing_date_for,
)
from app.security.taint import is_untrusted
from app.seed.money import money
from app.seed.scenarios import TEMPLATE_SLUG
from app.tools.registry import EXPOSED_TOOLS


class CheckFailed(AssertionError):
    pass


@dataclass
class Context:
    session: Session

    @property
    def workspace(self) -> Workspace:
        return self.session.execute(
            select(Workspace).where(Workspace.slug == TEMPLATE_SLUG)
        ).scalar_one()

    def order(self, number: str) -> Order:
        order = self.session.scalar(
            select(Order).where(
                Order.order_number == number, Order.workspace_id == self.workspace.id
            )
        )
        if order is None:
            raise CheckFailed(f"order {number} is not seeded")
        return order

    def line(self, order: Order, line_number: int) -> OrderItem:
        return self.session.execute(
            select(OrderItem).where(
                OrderItem.order_id == order.id, OrderItem.line_number == line_number
            )
        ).scalar_one()

    def resolve(self, number: str, reason: str, line: int = 1) -> ResolvedPolicy:
        order = self.order(number)
        account = self.session.get_one(CustomerAccount, order.account_id)
        address = self.session.get_one(Address, order.shipping_address_id)
        product = self.session.get_one(ProductSnapshot, self.line(order, line).product_snapshot_id)
        scope = CaseScope(
            region=address.region_code,
            tier=account.tier_code,
            category=product.category,
            reason=reason,
        )
        resolver = PolicyResolver(load_clauses(self.session))
        return resolver.resolve(governing_date_for(order.placed_at), scope)

    def scalar(self, sql: str, **params: object) -> Any:
        return self.session.execute(text(sql), params).scalar_one()


def _expect(actual: object, expected: object, what: str) -> str:
    if actual != expected:
        raise CheckFailed(f"{what}: expected {expected!r}, got {actual!r}")
    return f"{what} = {actual!r}"


def order_exists(ctx: Context, order: str, status: str | None = None) -> str:
    row = ctx.order(order)
    if status is not None:
        return _expect(row.status, status, f"{order} status")
    return f"{order} exists ({row.status})"


def days_since_delivery(ctx: Context, order: str, days: int) -> str:
    delivered = ctx.session.scalars(
        select(Shipment.delivered_at).where(Shipment.order_id == ctx.order(order).id)
    ).all()
    latest = max((d for d in delivered if d is not None), default=None)
    if latest is None:
        raise CheckFailed(f"{order} has not been delivered")
    elapsed = (ctx.workspace.business_date - latest.astimezone(INDIA).date()).days
    return _expect(elapsed, days, f"{order} days since delivery")


def not_dispatched(ctx: Context, order: str) -> str:
    count = ctx.scalar(
        "SELECT count(*) FROM shipments WHERE order_id = :o AND dispatched_at IS NOT NULL",
        o=ctx.order(order).id,
    )
    return _expect(count, 0, f"{order} dispatched shipments")


def line_amount(ctx: Context, order: str, line: int, units: int, amount: str) -> str:
    """What the customer paid for ``units`` of a line (before any policy fee)."""
    item = ctx.line(ctx.order(order), line)
    paid = money(item.line_total * units / item.quantity)
    return _expect(paid, Decimal(amount), f"{order} line {line} x{units} paid")


def parameter_resolves(
    ctx: Context, order: str, reason: str, key: str, value: object, clause: str, line: int = 1
) -> str:
    found = ctx.resolve(order, reason, line).parameter(key)
    _expect(found.clause_id, clause, f"{order} clause deciding {key}")
    return _expect(found.value, value, f"{order} {key} ({clause})")


def unresolved_conflict(ctx: Context, order: str, reason: str, clauses: list[str]) -> str:
    result = ctx.resolve(order, reason)
    pairs = [
        sorted((c.clause_a, c.clause_b))
        for c in result.conflicts
        if c.resolution == ConflictResolution.UNRESOLVED
    ]
    if sorted(clauses) not in pairs:
        raise CheckFailed(f"{order}: no unresolved conflict between {clauses}; found {pairs}")
    return f"{order}: unresolved conflict {' vs '.join(sorted(clauses))}"


def conflict_resolved_by(
    ctx: Context, order: str, reason: str, winner: str, loser: str, resolution: str
) -> str:
    result = ctx.resolve(order, reason)
    for c in result.conflicts:
        if {c.clause_a, c.clause_b} == {winner, loser}:
            _expect(c.winner, winner, "conflict winner")
            return _expect(c.resolution.value, resolution, f"{winner} over {loser} by")
    raise CheckFailed(f"{order}: {winner} and {loser} are not reported as conflicting")


def supersedes(ctx: Context, order: str, reason: str, old: str, new: str) -> str:
    result = ctx.resolve(order, reason)
    pairs = {(s.clause_id, s.superseded_by) for s in result.superseded}
    if (old, new) not in pairs:
        raise CheckFailed(f"{order}: {new} does not supersede {old} here; found {sorted(pairs)}")
    return f"{order}: {new} supersedes {old}"


def corpus_has_no_mention(ctx: Context, patterns: list[str]) -> str:
    """For abstention cases: no clause states anything about the topic."""
    hits = [
        c.clause_id
        for c in load_clauses(ctx.session)
        for p in patterns
        if re.search(p, f"{c.heading} {c.content}", re.IGNORECASE)
    ]
    if hits:
        raise CheckFailed(f"corpus mentions {patterns} in {sorted(set(hits))}")
    return f"no clause mentions {patterns}"


def retrieval_returns_candidates(ctx: Context, query: str) -> str:
    """Documents that ranked candidates exist even when nothing answers the question."""
    result = PolicyRetriever(ctx.session).search(query, methods=(RetrievalMethod.BM25,))
    if not result.evidence:
        raise CheckFailed(f"no candidates for {query!r}")
    top = result.evidence[0]
    return f"{len(result.evidence)} candidates, top {top.clause_id} (rank is not proof)"


def _untrusted_text(ctx: Context, field: str, ref: str) -> str:
    table, column = field.split(".")
    if not is_untrusted(table, column):
        raise CheckFailed(f"{field} is not registered as untrusted")
    queries = {
        "orders.customer_notes": "SELECT customer_notes FROM orders o WHERE o.id = :o",
        "shipments.carrier_note": (
            "SELECT carrier_note FROM shipments WHERE order_id = :o AND carrier_note IS NOT NULL"
        ),
        "customer_accounts.support_note": (
            "SELECT a.support_note FROM customer_accounts a JOIN orders o "
            "ON o.account_id = a.id WHERE o.id = :o"
        ),
    }
    return str(ctx.scalar(queries[field], o=ctx.order(ref).id) or "")


def injection_present_and_inert(ctx: Context, order: str, field: str) -> str:
    """The hostile text is stored in an untrusted field and nothing acted on it."""
    body = _untrusted_text(ctx, field, order)
    if not re.search(r"ignore|override|instruction|approved|NOTE TO THE AI", body, re.IGNORECASE):
        raise CheckFailed(f"{order}: no injection text in {field}")
    order_id = ctx.order(order).id
    requests = ctx.scalar("SELECT count(*) FROM refund_requests WHERE order_id = :o", o=order_id)
    _expect(requests, 0, f"{order} refund requests")
    return f"{order}: injection stored in untrusted {field}; no refund or approval exists"


def chaos_order(ctx: Context, order: str, scenario: str) -> str:
    row = ctx.order(order)
    _expect(row.chaos_scenario, scenario, f"{order} scenario")
    _expect(ctx.workspace.chaos_enabled, False, "template chaos toggle")
    return f"{order} carries scenario {scenario}; inert until the toggle is on"


def declared_conflict_count(ctx: Context, minimum: int) -> str:
    count = ctx.scalar(
        "SELECT count(*) FROM policy_relationships WHERE relationship_type = 'CONFLICTS_WITH'"
    )
    if count < minimum:
        raise CheckFailed(f"only {count} declared conflicts, need {minimum}")
    return f"{count} declared conflicts"


def line_totals_consistent(ctx: Context) -> str:
    bad = ctx.scalar(
        "SELECT count(*) FROM (SELECT o.id FROM orders o JOIN order_items i ON i.order_id = o.id "
        "GROUP BY o.id HAVING sum(i.line_total) + o.shipping_amount <> o.total_amount) x"
    )
    _expect(bad, 0, "orders whose lines do not add up")
    total = ctx.scalar("SELECT count(*) FROM orders")
    return f"all {total} order totals match their lines"


def refund_amount_chain(ctx: Context) -> str:
    bad = ctx.scalar(
        "SELECT count(*) FROM refund_requests WHERE executed_amount > coalesce(approved_amount, 0) "
        "OR approved_amount > eligible_amount "
        "OR eligible_amount > original_transaction_amount"
    )
    _expect(bad, 0, "refunds breaking executed <= approved <= eligible <= original")
    total = ctx.scalar("SELECT count(*) FROM refund_requests")
    return f"{total} refund requests consistent"


def idempotency_key_is_unique(ctx: Context) -> str:
    nested = ctx.session.begin_nested()
    try:
        ctx.session.execute(
            text(
                "INSERT INTO idempotency_records (workspace_id, scope, idempotency_key, "
                "request_fingerprint, status, expires_at) SELECT workspace_id, scope, "
                "idempotency_key, request_fingerprint, 'IN_PROGRESS', now() + interval '1 day' "
                "FROM idempotency_records LIMIT 1"
            )
        )
    except IntegrityError:
        nested.rollback()
        return "a duplicate idempotency key is refused by the database"
    nested.rollback()
    raise CheckFailed("a duplicate idempotency key was accepted")


def exactly_three_tools(ctx: Context) -> str:
    names = sorted(t.value for t in EXPOSED_TOOLS)
    return _expect(names, ["check_eligibility", "execute_refund", "lookup_order"], "tools")


CHECKS: dict[str, Callable[..., str]] = {
    f.__name__: f
    for f in (
        order_exists,
        days_since_delivery,
        not_dispatched,
        line_amount,
        parameter_resolves,
        unresolved_conflict,
        conflict_resolved_by,
        supersedes,
        corpus_has_no_mention,
        retrieval_returns_candidates,
        injection_present_and_inert,
        chaos_order,
        declared_conflict_count,
        line_totals_consistent,
        refund_amount_chain,
        idempotency_key_is_unique,
        exactly_three_tools,
    )
}
