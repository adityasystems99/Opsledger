"""Turn the catalogue and scenarios into database rows, deterministically.

Every primary key is ``stable_id(...)`` of a natural key, and every timestamp is derived
from the scenario dates, so two runs produce identical rows.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.db.models import (
    AccountTier,
    Address,
    ApprovalEvent,
    ApprovalRequest,
    ClaimAssessment,
    ClaimEvidence,
    ComplaintCase,
    ComplaintMessage,
    Customer,
    CustomerAccount,
    DamageClaim,
    FinancialLedgerEntry,
    IdempotencyRecord,
    Order,
    OrderItem,
    PaymentRecord,
    ProductSnapshot,
    RefundItem,
    RefundRequest,
    RefundTransaction,
    Shipment,
    ShipmentEvent,
    TransactionEvent,
    Workspace,
)
from app.domain.enums import (
    ActorType,
    ApprovalEventType,
    ApprovalStatus,
    AssessmentOutcome,
    AssessorType,
    DamageClaimStatus,
    IdempotencyStatus,
    LedgerAccount,
    LedgerDirection,
    LedgerEntryType,
    MessageAuthor,
    PaymentMethod,
    PaymentStatus,
    ReconciliationStatus,
    RefundMethod,
    RefundReason,
    RefundRequestStatus,
    RefundTransactionState,
    RegionCode,
    ShipmentStatus,
    TransactionEventType,
    TrustLevel,
    WorkspaceKind,
)
from app.domain.ids import stable_id
from app.seed import catalog
from app.seed.money import ZERO, LineAmounts, money, price_lines, refund_for_units
from app.seed.scenarios import (
    BUSINESS_DATE,
    ORDERS,
    TEMPLATE_SLUG,
    OrderSpec,
    Refund,
    Ship,
)

IST = ZoneInfo("Asia/Kolkata")
SLA_DAYS = {RegionCode.METRO: 3, RegionCode.STANDARD: 5, RegionCode.REMOTE: 10}
PICKUP_FEE = Decimal("99.00")
FEE_FREE_TIERS = {"GOLD", "PLATINUM"}


def at(day: str, hh: int = 10, mm: int = 0) -> datetime:
    """An IST wall-clock moment on an ISO date, as an aware UTC datetime."""
    return datetime.combine(date.fromisoformat(day), time(hh, mm), IST).astimezone(UTC)


def placed_at(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=IST).astimezone(UTC)


def sha256_json(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


def product_hash(p: catalog.ProductSpec) -> str:
    return sha256_json(
        {"sku": p.sku, "name": p.name, "category": p.category.value, "brand": p.brand,
         "price": str(p.price), "gst_bps": p.gst_bps}
    )  # fmt: skip


def seed_checksum(seed_version: str) -> str:
    """Fingerprint of the seed's inputs. Changes to the building code are covered by
    ``SEED_VERSION``; a test pins the rows so that such a change cannot go unnoticed."""
    return sha256_json(
        {
            "version": seed_version,
            "business_date": BUSINESS_DATE,
            "tiers": repr(catalog.TIERS),
            "customers": repr(catalog.CUSTOMERS),
            "extra_addresses": repr(sorted(catalog.EXTRA_ADDRESSES.items())),
            "products": repr(catalog.PRODUCTS),
            "orders": repr(ORDERS),
            "cities": repr(sorted(catalog.CITIES.items())),
            "carriers": repr(catalog.CARRIERS),
            "reviewers": repr(catalog.REVIEWERS),
            "shipping": repr((catalog.FREE_SHIPPING_FROM, catalog.SHIPPING_FEE)),
            "pickup_fee": repr(PICKUP_FEE),
            "sla_days": repr(sorted(SLA_DAYS.items())),
            "fee_free_tiers": repr(sorted(FEE_FREE_TIERS)),  # a set: repr order varies
        }
    )


def ensure_reference_data(session: Session) -> None:
    """Global rows shared by every workspace: tiers and product snapshots."""
    for code, name, rank, min_spend, description in catalog.TIERS:
        tier = session.get(AccountTier, code.value)
        if tier is None:
            tier = AccountTier(code=code.value)
            session.add(tier)
        tier.name = name
        tier.rank = rank
        tier.min_trailing_year_spend = Decimal(min_spend)
        tier.description = description
    for p in catalog.PRODUCTS:
        digest = product_hash(p)
        pid = stable_id("product_snapshot", p.sku, digest)
        if session.get(ProductSnapshot, pid) is None:
            session.add(
                ProductSnapshot(
                    id=pid,
                    sku=p.sku,
                    name=p.name,
                    category=p.category.value,
                    brand=p.brand,
                    list_price=p.price,
                    gst_rate_bps=p.gst_bps,
                    attributes={"synthetic": True},
                    content_hash=digest,
                )
            )
    session.flush()


@dataclass
class _Ctx:
    session: Session
    ws: Workspace
    customers: dict[str, catalog.CustomerSpec]
    account_ids: dict[str, object]
    address_ids: dict[str, object]
    regions: dict[str, RegionCode]
    products: dict[str, catalog.ProductSpec]

    def wid(self, kind: str, *parts: object) -> object:
        return stable_id(kind, self.ws.slug, *parts)

    @property
    def tag(self) -> str:
        """Keeps references that are unique across workspaces from colliding in a copy. The
        template keeps the plain form."""
        if self.ws.slug == TEMPLATE_SLUG:
            return ""
        return f"-{stable_id('workspace', self.ws.slug).hex[:10]}"


def build_workspace(
    session: Session,
    *,
    slug: str,
    seed_version: str,
    kind: WorkspaceKind = WorkspaceKind.TEMPLATE,
    chaos_enabled: bool = False,
    expires_at: datetime | None = None,
) -> Workspace:
    """Create a workspace and all of its rows. The caller owns the transaction."""
    ensure_reference_data(session)
    ws = Workspace(
        id=stable_id("workspace", slug),
        slug=slug,
        kind=kind.value,
        business_date=date.fromisoformat(BUSINESS_DATE),
        chaos_enabled=chaos_enabled,
        expires_at=expires_at,
        seed_version=seed_version,
        seed_checksum=seed_checksum(seed_version),
    )
    session.add(ws)
    session.flush()
    ctx = _Ctx(session, ws, {}, {}, {}, {}, {p.sku: p for p in catalog.PRODUCTS})
    _build_customers(ctx)
    for spec in ORDERS:
        _build_order(ctx, spec)
    session.flush()
    return ws


def _build_customers(ctx: _Ctx) -> None:
    for c in catalog.CUSTOMERS:
        ctx.customers[c.ref] = c
        cid = ctx.wid("customer", c.ref)
        first, last = c.name.lower().split(" ", 1)
        ctx.session.add(
            Customer(
                id=cid,
                workspace_id=ctx.ws.id,
                customer_ref=c.ref,
                full_name=c.name,
                email=f"{first}.{last.replace(' ', '')}.{c.ref.lower()}@example.com",
                phone=f"+91-00000-{int(c.ref[1:]):05d}",
            )
        )
        ctx.session.flush()
        account_id = ctx.wid("account", c.ref)
        ctx.account_ids[c.ref] = account_id
        ctx.session.add(
            CustomerAccount(
                id=account_id,
                workspace_id=ctx.ws.id,
                customer_id=cid,
                account_number=f"ACC-{int(c.ref[1:]):05d}",
                tier_code=c.tier.value,
                status=c.status.value,
                opened_at=at(c.opened, 9),
                support_note=c.support_note,
            )
        )
        cities = [("home", c.city)]
        if c.ref in catalog.EXTRA_ADDRESSES:
            cities.append(("previous", catalog.EXTRA_ADDRESSES[c.ref]))
        for n, (label, city_key) in enumerate(cities, start=1):
            city, state, postal, region = catalog.CITIES[city_key]
            address_id = ctx.wid("address", c.ref, n)
            ctx.session.add(
                Address(
                    id=address_id,
                    workspace_id=ctx.ws.id,
                    customer_id=cid,
                    label=label,
                    line1=f"Flat {10 + int(c.ref[1:])}, Example Residency",
                    line2=f"{n}th Cross Road (synthetic address)",
                    city=city,
                    state_code=state,
                    postal_code=postal,
                    country_code="IN",
                    region_code=region.value,
                )
            )
            if n == 1:
                ctx.address_ids[c.ref] = address_id
                ctx.regions[c.ref] = region
    ctx.session.flush()


def _promised(spec: OrderSpec, ship: Ship, region: RegionCode) -> date:
    if ship.promised:
        return date.fromisoformat(ship.promised)
    start = (
        date.fromisoformat(ship.dispatched)
        if ship.dispatched
        else placed_at(spec.placed).astimezone(IST).date() + timedelta(days=1)
    )
    return start + timedelta(days=SLA_DAYS[region])


@dataclass(frozen=True)
class OrderTotals:
    lines: list[LineAmounts]
    subtotal: Decimal
    discount: Decimal
    tax: Decimal
    shipping: Decimal
    total: Decimal


def order_totals(spec: OrderSpec) -> OrderTotals:
    """What an order costs. Used to build it and to preview it before it is saved."""
    products = {p.sku: p for p in catalog.PRODUCTS}
    priced = price_lines(
        [(products[sku].price, qty, products[sku].gst_bps) for sku, qty in spec.lines],
        money(spec.discount),
    )
    subtotal = sum((line.gross for line in priced), ZERO)
    discount = sum((line.discount for line in priced), ZERO)
    tax = sum((line.tax for line in priced), ZERO)
    shipping = ZERO if subtotal - discount >= catalog.FREE_SHIPPING_FROM else catalog.SHIPPING_FEE
    return OrderTotals(priced, subtotal, discount, tax, shipping,
                       subtotal - discount + shipping + tax)  # fmt: skip


def add_order(session: Session, ws: Workspace, spec: OrderSpec) -> None:
    """Add one order to a workspace that already holds the seeded customers."""
    customer = next(c for c in catalog.CUSTOMERS if c.ref == spec.customer)
    ctx = _Ctx(session, ws, {}, {}, {}, {}, {p.sku: p for p in catalog.PRODUCTS})
    ctx.customers[customer.ref] = customer
    ctx.account_ids[customer.ref] = ctx.wid("account", customer.ref)
    ctx.address_ids[customer.ref] = ctx.wid("address", customer.ref, 1)  # the home address
    ctx.regions[customer.ref] = catalog.CITIES[customer.city][3]
    _build_order(ctx, spec, cash_on_arrival=True)
    session.flush()


def _build_order(ctx: _Ctx, spec: OrderSpec, *, cash_on_arrival: bool = False) -> None:
    s = ctx.session
    customer = ctx.customers[spec.customer]
    region = ctx.regions[spec.customer]
    placed = placed_at(spec.placed)
    products = [ctx.products[sku] for sku, _ in spec.lines]
    totals = order_totals(spec)
    priced, shipping, total = totals.lines, totals.shipping, totals.total
    subtotal, discount, tax = totals.subtotal, totals.discount, totals.tax

    order_id = ctx.wid("order", spec.number)
    s.add(
        Order(
            id=order_id,
            workspace_id=ctx.ws.id,
            order_number=spec.number,
            account_id=ctx.account_ids[spec.customer],
            shipping_address_id=ctx.address_ids[spec.customer],
            status=spec.status.value,
            placed_at=placed,
            subtotal_amount=subtotal,
            discount_amount=discount,
            shipping_amount=shipping,
            tax_amount=tax,
            total_amount=total,
            chaos_scenario=spec.chaos.value if spec.chaos else None,
            customer_notes=spec.notes,
        )
    )
    s.flush()

    # Shipments and their tracking history.
    shipment_of_line: dict[int, object] = {}
    delivered_lines: set[int] = set()
    delivered_at: datetime | None = None
    for n, ship in enumerate(spec.shipments, start=1):
        shipment_id = ctx.wid("shipment", spec.number, n)
        carrier = catalog.CARRIERS[(int(hashlib.sha256(spec.number.encode()).hexdigest(), 16)
                                    + n) % len(catalog.CARRIERS)]  # fmt: skip
        dispatched = at(ship.dispatched, 10) if ship.dispatched else None
        delivered = at(ship.delivered, 15, 30) if ship.delivered else None
        cancelled = at(ship.cancelled, 12) if ship.cancelled else None
        promised = _promised(spec, ship, region)
        s.add(
            Shipment(
                id=shipment_id,
                order_id=order_id,
                shipment_number=n,
                carrier=carrier,
                tracking_number=f"SIM{stable_id('tracking', spec.number, n).hex[:12].upper()}"
                f"{ctx.tag}",
                status=ship.status.value,
                promised_delivery_date=promised,
                dispatched_at=dispatched,
                delivered_at=delivered,
                cancelled_at=cancelled,
                carrier_note=ship.carrier_note,
            )
        )
        s.flush()
        for seq, (status, when, where, text) in enumerate(
            _tracking(ship, placed, dispatched, delivered, cancelled, promised), start=1
        ):
            s.add(
                ShipmentEvent(
                    id=ctx.wid("shipment_event", spec.number, n, seq),
                    shipment_id=shipment_id,
                    sequence=seq,
                    status=status.value,
                    occurred_at=when,
                    location=where,
                    description=text,
                )
            )
        for line_no in ship.lines:
            shipment_of_line[line_no] = shipment_id
            if ship.status == ShipmentStatus.DELIVERED:
                delivered_lines.add(line_no)
        if delivered is not None:
            delivered_at = delivered

    cancelled_qty = dict(spec.cancelled_lines)
    item_ids: dict[int, object] = {}
    for line_no, (product, line) in enumerate(zip(products, priced, strict=True), start=1):
        item_id = ctx.wid("order_item", spec.number, line_no)
        item_ids[line_no] = item_id
        cancelled_units = cancelled_qty.get(line_no, 0)
        s.add(
            OrderItem(
                id=item_id,
                order_id=order_id,
                line_number=line_no,
                product_snapshot_id=stable_id(
                    "product_snapshot", product.sku, product_hash(product)
                ),
                shipment_id=shipment_of_line.get(line_no),
                quantity=line.quantity,
                unit_price=line.unit_price,
                discount_amount=line.discount,
                tax_amount=line.tax,
                line_total=line.total,
                quantity_fulfilled=(line.quantity - cancelled_units)
                if line_no in delivered_lines
                else 0,
                quantity_cancelled=cancelled_units,
            )
        )
    s.flush()

    cash = spec.payment == PaymentMethod.CASH_ON_DELIVERY
    if cash_on_arrival and cash and delivered_at is None:
        return  # nothing is collected until the parcel arrives; a new order has no refunds yet

    # Payment captured (at delivery for cash on delivery).
    payment_id = ctx.wid("payment", spec.number)
    captured = (
        delivered_at
        if spec.payment == PaymentMethod.CASH_ON_DELIVERY and delivered_at
        else placed + timedelta(minutes=1)
    )
    s.add(
        PaymentRecord(
            id=payment_id,
            order_id=order_id,
            payment_reference=f"PAY-SIM-{spec.number.removeprefix('ORD-')}{ctx.tag}",
            method=spec.payment.value,
            status=PaymentStatus.CAPTURED.value,
            amount=total,
            captured_at=captured,
        )
    )
    s.flush()
    _journal(ctx, spec.number, "payment", order_id, captured, total,
             LedgerEntryType.PAYMENT_CAPTURED, payment_record_id=payment_id)  # fmt: skip

    case_id = None
    if spec.complaint:
        case_id = _build_complaint(ctx, spec, order_id, item_ids)

    for r_no, refund in enumerate(spec.refunds, start=1):
        _build_refund(
            ctx, spec, r_no, refund, order_id, payment_id, total, shipping, priced,
            item_ids, customer.tier.value, case_id,
        )  # fmt: skip


def _tracking(
    ship: Ship,
    placed: datetime,
    dispatched: datetime | None,
    delivered: datetime | None,
    cancelled: datetime | None,
    promised: date,
) -> list[tuple[ShipmentStatus, datetime, str | None, str]]:
    SS = ShipmentStatus
    events: list[tuple[ShipmentStatus, datetime, str | None, str]] = [
        (SS.LABEL_CREATED, placed + timedelta(hours=2), "Fulfilment centre",
         "Shipping label created")
    ]  # fmt: skip
    if cancelled:
        events.append((SS.CANCELLED, cancelled, "Fulfilment centre", "Shipment cancelled"))
        return events
    if dispatched is None:
        return events
    events.append((SS.DISPATCHED, dispatched, "Fulfilment centre", "Handed to carrier"))
    if ship.status == SS.DISPATCHED:
        return events
    events.append((SS.IN_TRANSIT, dispatched + timedelta(hours=8), "Sorting hub", "In transit"))
    late_moment = at(promised.isoformat(), 20)
    if ship.status == SS.LOST:
        events.append((SS.LOST, dispatched + timedelta(days=14), None,
                       "No scan for 10 days; declared lost by carrier"))  # fmt: skip
        return events
    if ship.status == SS.DELAYED or (delivered and delivered > late_moment):
        events.append((SS.DELAYED, late_moment, "Sorting hub", "Delayed in transit"))
    if ship.status == SS.OUT_FOR_DELIVERY:
        events.append((SS.OUT_FOR_DELIVERY, dispatched + timedelta(days=2, hours=-2),
                       "Local delivery centre", "Out for delivery"))  # fmt: skip
    if delivered:
        events.append((SS.OUT_FOR_DELIVERY, delivered - timedelta(hours=7),
                       "Local delivery centre", "Out for delivery"))  # fmt: skip
        events.append((SS.DELIVERED, delivered, "Customer address", "Delivered"))
    return events


def _journal(
    ctx: _Ctx,
    order_number: str,
    kind: str,
    order_id: object,
    when: datetime,
    amount: Decimal,
    entry_type: LedgerEntryType,
    *,
    payment_record_id: object | None = None,
    refund_transaction_id: object | None = None,
    discriminator: object = 0,
) -> None:
    if entry_type == LedgerEntryType.PAYMENT_CAPTURED:
        legs = ((LedgerAccount.PROVIDER_CLEARING, LedgerDirection.DEBIT),
                (LedgerAccount.SALES_RECEIPTS, LedgerDirection.CREDIT))  # fmt: skip
    else:
        legs = ((LedgerAccount.REFUNDS_PAID, LedgerDirection.DEBIT),
                (LedgerAccount.PROVIDER_CLEARING, LedgerDirection.CREDIT))  # fmt: skip
    journal = ctx.wid("journal", order_number, kind, discriminator)
    for leg, (account, direction) in enumerate(legs, start=1):
        ctx.session.add(
            FinancialLedgerEntry(
                id=ctx.wid("ledger", order_number, kind, discriminator, leg),
                workspace_id=ctx.ws.id,
                journal_id=journal,
                order_id=order_id,
                payment_record_id=payment_record_id,
                refund_transaction_id=refund_transaction_id,
                entry_type=entry_type.value,
                account_code=account.value,
                direction=direction.value,
                amount=amount,
                occurred_at=when,
                description=f"{entry_type.value.replace('_', ' ').lower()} {order_number}",
            )
        )
    ctx.session.flush()


_TRUST = {
    MessageAuthor.CUSTOMER: TrustLevel.UNTRUSTED,
    MessageAuthor.AGENT: TrustLevel.SYSTEM_GENERATED,
    MessageAuthor.REVIEWER: TrustLevel.STAFF,
    MessageAuthor.SYSTEM: TrustLevel.SYSTEM_GENERATED,
}
_CLAIM_STATUS = {
    AssessmentOutcome.SUPPORTED: DamageClaimStatus.SUPPORTED,
    AssessmentOutcome.PARTIALLY_SUPPORTED: DamageClaimStatus.PARTIALLY_SUPPORTED,
    AssessmentOutcome.NOT_SUPPORTED: DamageClaimStatus.NOT_SUPPORTED,
    AssessmentOutcome.NEEDS_EVIDENCE: DamageClaimStatus.NEEDS_EVIDENCE,
}


def _build_complaint(
    ctx: _Ctx, spec: OrderSpec, order_id: object, item_ids: dict[int, object]
) -> object:
    c = spec.complaint
    if c is None:
        raise ValueError(f"{spec.number} has no complaint")
    s = ctx.session
    case_id = ctx.wid("complaint", spec.number)
    opened = at(c.opened_on, 11)
    s.add(
        ComplaintCase(
            id=case_id,
            workspace_id=ctx.ws.id,
            case_number=f"CASE-{spec.number.removeprefix('ORD-')}",
            customer_account_id=ctx.account_ids[spec.customer],
            order_id=order_id,
            category=c.category.value,
            state=c.state.value,
            priority=c.priority.value,
            opened_at=opened,
            closed_at=at(c.closed_on, 17) if c.closed_on else None,
            escalation_reason=c.escalation_reason,
        )
    )
    s.flush()
    for seq, (author, body) in enumerate(c.messages, start=1):
        s.add(
            ComplaintMessage(
                id=ctx.wid("message", spec.number, seq),
                complaint_case_id=case_id,
                sequence=seq,
                author_role=author.value,
                trust_level=_TRUST[author].value,
                body=body,
                sent_at=opened + timedelta(hours=seq - 1),
            )
        )
    if c.damage:
        d = c.damage
        claim_id = ctx.wid("damage_claim", spec.number, d.line)
        reported = at(d.reported_on, 11, 30)
        s.add(
            DamageClaim(
                id=claim_id,
                complaint_case_id=case_id,
                order_id=order_id,
                order_item_id=item_ids[d.line],
                damage_type=d.damage_type.value,
                claimed_quantity=d.claimed,
                status=_CLAIM_STATUS[d.outcome].value,
                reported_at=reported,
                description=c.messages[0][1] if c.messages else None,
            )
        )
        s.flush()
        for n, (etype, description) in enumerate(d.evidence, start=1):
            s.add(
                ClaimEvidence(
                    id=ctx.wid("evidence", spec.number, n),
                    damage_claim_id=claim_id,
                    evidence_type=etype.value,
                    storage_uri=f"synthetic://evidence/{spec.number}/{n}",
                    sha256=hashlib.sha256(
                        f"synthetic-evidence/{spec.number}/{n}".encode()
                    ).hexdigest(),
                    submitted_by_role=MessageAuthor.CUSTOMER.value,
                    submitted_at=reported + timedelta(minutes=5 * n),
                    description=description,
                )
            )
        sufficient = d.outcome in (
            AssessmentOutcome.SUPPORTED,
            AssessmentOutcome.PARTIALLY_SUPPORTED,
        )
        s.add(
            ClaimAssessment(
                id=ctx.wid("assessment", spec.number, 1),
                damage_claim_id=claim_id,
                sequence=1,
                assessor_type=AssessorType.HUMAN_REVIEWER.value,
                assessed_by=catalog.REVIEWERS[0],
                outcome=d.outcome.value,
                supported_quantity=d.supported,
                evidence_sufficient=sufficient,
                policy_clause_ids=["POL-04-1.1", "POL-04-1.2"] if sufficient else ["POL-04-1.3"],
                notes=None,
                risk_flags={},
                assessed_at=reported + timedelta(hours=20),
            )
        )
        s.flush()
    return case_id


def _build_refund(
    ctx: _Ctx,
    spec: OrderSpec,
    r_no: int,
    refund: Refund,
    order_id: object,
    payment_id: object,
    order_total: Decimal,
    shipping: Decimal,
    priced: list[LineAmounts],
    item_ids: dict[int, object],
    tier: str,
    case_id: object | None,
) -> None:
    s = ctx.session
    number = f"RFD-{spec.number.removeprefix('ORD-')}-{r_no}"
    requested_at = at(refund.requested_on, 10)
    supported = dict(refund.supported) if refund.supported is not None else dict(refund.lines)

    requested_lines = {ln: refund_for_units(priced[ln - 1], q) for ln, q in refund.lines}
    eligible_lines = {ln: refund_for_units(priced[ln - 1], supported.get(ln, 0))
                      for ln, _ in refund.lines}  # fmt: skip
    if refund.shipping_only:
        computed_request = shipping
        computed_eligible = shipping
    else:
        extra = shipping if refund.include_shipping else ZERO
        computed_request = sum(requested_lines.values(), ZERO) + extra
        computed_eligible = sum(eligible_lines.values(), ZERO) + extra
        if refund.reason == RefundReason.CHANGE_OF_MIND and tier not in FEE_FREE_TIERS:
            computed_eligible -= PICKUP_FEE  # POL-01-4.1
    requested = money(refund.requested_amount) if refund.requested_amount else computed_request

    outcome = refund.outcome
    eligible: Decimal | None
    if outcome == "ESCALATED":
        eligible = None
    elif outcome == "INELIGIBLE":
        eligible = ZERO
    else:
        eligible = computed_eligible
    approved = eligible if outcome == "EXECUTED" else None
    status = {
        "EXECUTED": RefundRequestStatus.APPROVED,  # becomes EXECUTED after the transaction
        "INELIGIBLE": RefundRequestStatus.INELIGIBLE,
        "REJECTED": RefundRequestStatus.REJECTED,
        "ESCALATED": RefundRequestStatus.ESCALATED,
    }[outcome]

    request_id = ctx.wid("refund_request", number)
    request = RefundRequest(
        id=request_id,
        workspace_id=ctx.ws.id,
        request_number=number,
        order_id=order_id,
        payment_record_id=payment_id,
        complaint_case_id=case_id,
        reason=refund.reason.value,
        status=status.value,
        refund_method=RefundMethod.ORIGINAL_METHOD.value,
        original_transaction_amount=order_total,
        requested_amount=requested,
        eligible_amount=eligible,
        eligibility_assessed_at=None if eligible is None else requested_at + timedelta(minutes=5),
        eligibility_clause_ids=list(refund.clauses),
        approved_amount=approved,
        requested_at=requested_at,
    )
    s.add(request)
    s.flush()
    for ln, q in refund.lines:
        decided = outcome in ("EXECUTED", "INELIGIBLE")
        s.add(
            RefundItem(
                id=ctx.wid("refund_item", number, ln),
                refund_request_id=request_id,
                order_id=order_id,
                order_item_id=item_ids[ln],
                quantity_requested=q,
                quantity_approved=(supported.get(ln, 0) if outcome == "EXECUTED" else 0)
                if decided
                else None,
                requested_amount=requested_lines[ln],
                eligible_amount=None
                if eligible is None
                else (ZERO if outcome == "INELIGIBLE" else eligible_lines[ln]),
                approved_amount=eligible_lines[ln] if outcome == "EXECUTED" else None,
            )
        )
    s.flush()

    if outcome not in ("EXECUTED", "REJECTED"):
        return
    if eligible is None:
        raise ValueError(f"{number}: an approval needs an eligible amount")
    reviewer = catalog.REVIEWERS[2] if eligible > Decimal("25000") else catalog.REVIEWERS[r_no % 2]
    asked = requested_at + timedelta(minutes=6)
    decided_at = asked + timedelta(hours=2)
    quote = {"request": number, "amount": str(eligible), "clauses": list(refund.clauses),
             "lines": {str(k): str(v) for k, v in eligible_lines.items()}}  # fmt: skip
    approval_id = ctx.wid("approval", number)
    executed = outcome == "EXECUTED"
    completed_at = decided_at + timedelta(minutes=3)
    s.add(
        ApprovalRequest(
            id=approval_id,
            workspace_id=ctx.ws.id,
            refund_request_id=request_id,
            status=(ApprovalStatus.CONSUMED if executed else ApprovalStatus.REJECTED).value,
            amount=eligible,
            quote_hash=sha256_json(quote),
            requested_by="system:rules-engine",
            requested_at=asked,
            expires_at=asked + timedelta(hours=48),
            decided_by=reviewer,
            decided_at=decided_at,
            decision_reason=refund.reviewer_note
            or ("Quote matches policy and evidence." if executed else "Rejected."),
            consumed_at=decided_at + timedelta(minutes=1) if executed else None,
        )
    )
    s.flush()
    events = [(ApprovalEventType.REQUESTED, ActorType.SYSTEM, "system:rules-engine", asked)]
    if executed:
        events += [
            (ApprovalEventType.APPROVED, ActorType.REVIEWER, reviewer, decided_at),
            (ApprovalEventType.CONSUMED, ActorType.SYSTEM, "system:executor",
             decided_at + timedelta(minutes=1)),
        ]  # fmt: skip
    else:
        events.append((ApprovalEventType.REJECTED, ActorType.REVIEWER, reviewer, decided_at))
    for seq, (etype, actor_type, actor, when) in enumerate(events, start=1):
        s.add(
            ApprovalEvent(
                id=ctx.wid("approval_event", number, seq),
                approval_request_id=approval_id,
                sequence=seq,
                event_type=etype.value,
                actor_type=actor_type.value,
                actor_id=actor,
                reason=refund.reviewer_note if etype == ApprovalEventType.REJECTED else None,
                details={},
                occurred_at=when,
            )
        )
    s.flush()
    if not executed:
        return

    txn_id = ctx.wid("refund_transaction", number, 1)
    key = f"execute_refund:{number}:{stable_id('idem', number).hex[:16]}{ctx.tag}"
    submitted = decided_at + timedelta(minutes=2)
    s.add(
        RefundTransaction(
            id=txn_id,
            refund_request_id=request_id,
            approval_request_id=approval_id,
            order_id=order_id,
            payment_record_id=payment_id,
            idempotency_key=key,
            provider_reference=f"RFND-SIM-{number.removeprefix('RFD-')}{ctx.tag}",
            amount=eligible,
            state=RefundTransactionState.SUCCEEDED.value,
            reconciliation_status=ReconciliationStatus.MATCHED.value,
            attempt_count=1,
            submitted_at=submitted,
            completed_at=completed_at,
        )
    )
    s.flush()
    TS, TE = RefundTransactionState, TransactionEventType
    for seq, (tevent, before, after, attempt, code, when) in enumerate(
        (
            (TE.CREATED, None, TS.CREATED, None, None, submitted - timedelta(seconds=5)),
            (TE.SUBMIT_ATTEMPT, TS.CREATED, TS.SUBMITTED, 1, None, submitted),
            (TE.PROVIDER_ACCEPTED, TS.SUBMITTED, TS.SUCCEEDED, 1, 200, completed_at),
        ),
        start=1,
    ):
        s.add(
            TransactionEvent(
                id=ctx.wid("transaction_event", number, seq),
                refund_transaction_id=txn_id,
                sequence=seq,
                event_type=tevent.value,
                from_state=before.value if before else None,
                to_state=after.value,
                attempt_number=attempt,
                provider_status_code=code,
                details={},
                occurred_at=when,
            )
        )
    request.status = RefundRequestStatus.EXECUTED.value
    s.flush()
    _journal(ctx, spec.number, "refund", order_id, completed_at, eligible,
             LedgerEntryType.REFUND_EXECUTED, refund_transaction_id=txn_id,
             discriminator=r_no)  # fmt: skip
    s.add(
        IdempotencyRecord(
            id=ctx.wid("idempotency", number),
            workspace_id=ctx.ws.id,
            scope="execute_refund",
            idempotency_key=key,
            request_fingerprint=sha256_json(quote),
            status=IdempotencyStatus.COMPLETED.value,
            resource_type="refund_transaction",
            resource_id=txn_id,
            response={"status": "COMPLETED", "refund_request": number, "amount": str(eligible)},
            locked_until=None,
            completed_at=completed_at,
            created_at=submitted,
            expires_at=submitted + timedelta(days=30),
        )
    )
    s.flush()
