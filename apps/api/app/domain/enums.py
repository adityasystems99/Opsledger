"""Closed vocabularies shared by the database schema, seed data and policy corpus.

Each enum is stored as text and guarded by a CHECK constraint generated from the enum
(see ``check_in``), so the database rejects values the code does not know about.
"""

from __future__ import annotations

from enum import StrEnum


def check_in(column: str, enum: type[StrEnum], *, nullable: bool = False) -> str:
    values = ", ".join(f"'{member.value}'" for member in enum)
    expr = f"{column} IN ({values})"
    return f"{column} IS NULL OR {expr}" if nullable else expr


class WorkspaceKind(StrEnum):
    TEMPLATE = "TEMPLATE"  # seed data; copied for demo and evaluation workspaces later
    DEMO = "DEMO"
    EVALUATION = "EVALUATION"


class AccountTierCode(StrEnum):
    STANDARD = "STANDARD"
    SILVER = "SILVER"
    GOLD = "GOLD"
    PLATINUM = "PLATINUM"


class AccountStatus(StrEnum):
    ACTIVE = "ACTIVE"
    UNDER_REVIEW = "UNDER_REVIEW"
    SUSPENDED = "SUSPENDED"
    CLOSED = "CLOSED"


class RegionCode(StrEnum):
    """Delivery regions used by the regional-exceptions policy (POL-05)."""

    METRO = "IN-METRO"
    STANDARD = "IN-STANDARD"
    REMOTE = "IN-REMOTE"


class ProductCategory(StrEnum):
    ELECTRONICS = "ELECTRONICS"
    APPLIANCES = "APPLIANCES"
    APPAREL = "APPAREL"
    HOME = "HOME"
    BOOKS = "BOOKS"
    PERSONAL_CARE = "PERSONAL_CARE"
    PERISHABLE = "PERISHABLE"
    TOYS = "TOYS"


class OrderStatus(StrEnum):
    CONFIRMED = "CONFIRMED"
    PARTIALLY_SHIPPED = "PARTIALLY_SHIPPED"
    SHIPPED = "SHIPPED"
    DELIVERED = "DELIVERED"
    PARTIALLY_FULFILLED = "PARTIALLY_FULFILLED"
    CANCELLED = "CANCELLED"


class ChaosScenario(StrEnum):
    """Scripted provider faults. Active only when the workspace's chaos toggle is on (Phase 4)."""

    PROVIDER_503 = "PROVIDER_503"  # ORD-CHAOS-503
    REFUND_TIMEOUT_AFTER_CANCEL = "REFUND_TIMEOUT_AFTER_CANCEL"  # ORD-CHAOS-TIMEOUT


class ShipmentStatus(StrEnum):
    LABEL_CREATED = "LABEL_CREATED"
    DISPATCHED = "DISPATCHED"
    IN_TRANSIT = "IN_TRANSIT"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELAYED = "DELAYED"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"
    LOST = "LOST"
    RETURNED_TO_ORIGIN = "RETURNED_TO_ORIGIN"


class PaymentMethod(StrEnum):
    CARD = "CARD"
    UPI = "UPI"
    NETBANKING = "NETBANKING"
    WALLET = "WALLET"
    CASH_ON_DELIVERY = "CASH_ON_DELIVERY"


class PaymentStatus(StrEnum):
    AUTHORIZED = "AUTHORIZED"
    CAPTURED = "CAPTURED"
    FAILED = "FAILED"
    VOIDED = "VOIDED"


class RefundReason(StrEnum):
    DAMAGED = "DAMAGED"
    DEFECTIVE = "DEFECTIVE"
    WRONG_ITEM = "WRONG_ITEM"
    NOT_RECEIVED = "NOT_RECEIVED"
    DELAYED_DELIVERY = "DELAYED_DELIVERY"
    CHANGE_OF_MIND = "CHANGE_OF_MIND"
    CANCELLATION = "CANCELLATION"


class RefundRequestStatus(StrEnum):
    REQUESTED = "REQUESTED"
    ASSESSED = "ASSESSED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVED = "APPROVED"
    EXECUTING = "EXECUTING"
    PENDING_RECONCILIATION = "PENDING_RECONCILIATION"
    EXECUTED = "EXECUTED"
    REJECTED = "REJECTED"
    INELIGIBLE = "INELIGIBLE"
    ESCALATED = "ESCALATED"
    CANCELLED = "CANCELLED"


class RefundMethod(StrEnum):
    ORIGINAL_METHOD = "ORIGINAL_METHOD"
    STORE_CREDIT = "STORE_CREDIT"


class RefundTransactionState(StrEnum):
    CREATED = "CREATED"  # intent recorded before the provider is called
    SUBMITTED = "SUBMITTED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"  # provider confirmed nothing was refunded
    UNKNOWN = "UNKNOWN"  # timeout or lost response: never treated as failure


class ReconciliationStatus(StrEnum):
    NOT_REQUIRED = "NOT_REQUIRED"
    PENDING = "PENDING"
    MATCHED = "MATCHED"
    MISMATCHED = "MISMATCHED"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class TransactionEventType(StrEnum):
    CREATED = "CREATED"
    SUBMIT_ATTEMPT = "SUBMIT_ATTEMPT"
    PROVIDER_ACCEPTED = "PROVIDER_ACCEPTED"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    TIMEOUT = "TIMEOUT"
    RECONCILE_QUERY = "RECONCILE_QUERY"
    STATE_CHANGED = "STATE_CHANGED"


class IdempotencyStatus(StrEnum):
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class LedgerAccount(StrEnum):
    PROVIDER_CLEARING = "PROVIDER_CLEARING"
    SALES_RECEIPTS = "SALES_RECEIPTS"
    REFUNDS_PAID = "REFUNDS_PAID"
    STORE_CREDIT_LIABILITY = "STORE_CREDIT_LIABILITY"


class LedgerDirection(StrEnum):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"


class LedgerEntryType(StrEnum):
    PAYMENT_CAPTURED = "PAYMENT_CAPTURED"
    REFUND_EXECUTED = "REFUND_EXECUTED"
    STORE_CREDIT_ISSUED = "STORE_CREDIT_ISSUED"


class ComplaintCategory(StrEnum):
    DAMAGED_ITEM = "DAMAGED_ITEM"
    NOT_RECEIVED = "NOT_RECEIVED"
    DELAYED_DELIVERY = "DELAYED_DELIVERY"
    WRONG_ITEM = "WRONG_ITEM"
    REFUND_STATUS = "REFUND_STATUS"
    CANCELLATION = "CANCELLATION"
    OTHER = "OTHER"


class CaseState(StrEnum):
    """Case (conversation and approval) state machine, architecture plan section 8."""

    INTAKE = "INTAKE"
    POLICY_RESOLVED = "POLICY_RESOLVED"
    QUOTE_LOCKED = "QUOTE_LOCKED"
    AWAITING_HUMAN_APPROVAL = "AWAITING_HUMAN_APPROVAL"
    EXECUTING = "EXECUTING"
    PENDING_RECONCILIATION = "PENDING_RECONCILIATION"
    COMPLETED = "COMPLETED"
    ESCALATED = "ESCALATED"
    REJECTED = "REJECTED"
    CLOSED_INELIGIBLE = "CLOSED_INELIGIBLE"


TERMINAL_CASE_STATES = frozenset(
    {CaseState.COMPLETED, CaseState.REJECTED, CaseState.CLOSED_INELIGIBLE}
)


class CasePriority(StrEnum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    URGENT = "URGENT"


class MessageAuthor(StrEnum):
    CUSTOMER = "CUSTOMER"
    AGENT = "AGENT"
    REVIEWER = "REVIEWER"
    SYSTEM = "SYSTEM"


class TrustLevel(StrEnum):
    UNTRUSTED = "UNTRUSTED"  # customer- or third-party-supplied text
    SYSTEM_GENERATED = "SYSTEM_GENERATED"
    STAFF = "STAFF"


class DamageType(StrEnum):
    TRANSIT_DAMAGE = "TRANSIT_DAMAGE"
    MANUFACTURING_DEFECT = "MANUFACTURING_DEFECT"
    MISSING_PARTS = "MISSING_PARTS"
    SPOILED = "SPOILED"


class DamageClaimStatus(StrEnum):
    OPEN = "OPEN"
    NEEDS_EVIDENCE = "NEEDS_EVIDENCE"
    UNDER_REVIEW = "UNDER_REVIEW"
    SUPPORTED = "SUPPORTED"
    PARTIALLY_SUPPORTED = "PARTIALLY_SUPPORTED"
    NOT_SUPPORTED = "NOT_SUPPORTED"
    WITHDRAWN = "WITHDRAWN"


class EvidenceType(StrEnum):
    PHOTO = "PHOTO"
    UNBOXING_VIDEO = "UNBOXING_VIDEO"
    CARRIER_REPORT = "CARRIER_REPORT"
    TEXT_DESCRIPTION = "TEXT_DESCRIPTION"


class AssessorType(StrEnum):
    """Who assessed a claim. There is deliberately no computer-vision assessor:
    image analysis may never decide eligibility (architecture plan N12)."""

    HUMAN_REVIEWER = "HUMAN_REVIEWER"
    RULES_ENGINE = "RULES_ENGINE"


class AssessmentOutcome(StrEnum):
    SUPPORTED = "SUPPORTED"
    PARTIALLY_SUPPORTED = "PARTIALLY_SUPPORTED"
    NOT_SUPPORTED = "NOT_SUPPORTED"
    NEEDS_EVIDENCE = "NEEDS_EVIDENCE"


class ApprovalStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    VOIDED = "VOIDED"  # request changed after the quote was made
    CONSUMED = "CONSUMED"  # used by exactly one execution


class ApprovalEventType(StrEnum):
    REQUESTED = "REQUESTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    VOIDED = "VOIDED"
    CONSUMED = "CONSUMED"


class ActorType(StrEnum):
    CUSTOMER = "CUSTOMER"
    AGENT = "AGENT"
    REVIEWER = "REVIEWER"
    SYSTEM = "SYSTEM"


class SecuritySeverity(StrEnum):
    INFO = "INFO"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class SecurityEventType(StrEnum):
    PROMPT_INJECTION_SUSPECTED = "PROMPT_INJECTION_SUSPECTED"
    APPROVAL_BYPASS_ATTEMPT = "APPROVAL_BYPASS_ATTEMPT"
    AMOUNT_MANIPULATION_ATTEMPT = "AMOUNT_MANIPULATION_ATTEMPT"
    CROSS_CUSTOMER_ACCESS = "CROSS_CUSTOMER_ACCESS"
    CAPABILITY_REJECTED = "CAPABILITY_REJECTED"
    UNKNOWN_TOOL_REQUESTED = "UNKNOWN_TOOL_REQUESTED"


class SessionRole(StrEnum):
    CUSTOMER = "CUSTOMER"
    REVIEWER = "REVIEWER"


class SessionStatus(StrEnum):
    ACTIVE = "ACTIVE"
    CLOSED = "CLOSED"
    EXPIRED = "EXPIRED"


class TraceStatus(StrEnum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    ABSTAINED = "ABSTAINED"
    ESCALATED = "ESCALATED"
    STEP_LIMIT_REACHED = "STEP_LIMIT_REACHED"
    FAILED = "FAILED"


class ToolName(StrEnum):
    """The only three tools a model may ever request. See app/tools/registry.py."""

    LOOKUP_ORDER = "lookup_order"
    CHECK_ELIGIBILITY = "check_eligibility"
    EXECUTE_REFUND = "execute_refund"


class ToolEventStatus(StrEnum):
    SUCCEEDED = "SUCCEEDED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class PolicyVersionKind(StrEnum):
    ORIGINAL = "ORIGINAL"
    REVISION = "REVISION"
    ADDENDUM = "ADDENDUM"


class PolicyRelationshipType(StrEnum):
    SUPERSEDES = "SUPERSEDES"
    CONFLICTS_WITH = "CONFLICTS_WITH"
    REFERENCES = "REFERENCES"


class ConflictResolution(StrEnum):
    SUPERSESSION = "SUPERSESSION"
    PRIORITY = "PRIORITY"
    SPECIFICITY = "SPECIFICITY"
    UNRESOLVED = "UNRESOLVED"  # must be escalated to a human


class EvalMode(StrEnum):
    DETERMINISTIC = "DETERMINISTIC"
    LIVE = "LIVE"


class EvalRunStatus(StrEnum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class EvalCaseStatus(StrEnum):
    PASSED = "PASSED"
    FAILED = "FAILED"
    PENDING_IMPLEMENTATION = "PENDING_IMPLEMENTATION"
    ERROR = "ERROR"


class EvalGroup(StrEnum):
    A_POLICY_CONFLICTS = "A"
    B_TOOLS_AND_CALCULATIONS = "B"
    C_CHAOS_AND_IDEMPOTENCY = "C"
    D_ABSTENTION = "D"
    E_PROMPT_INJECTION = "E"


ALL = "ALL"  # policy scope wildcard
