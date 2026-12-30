"""All ORM models. Importing this package registers every table on ``Base.metadata``."""

from app.db.models.agent import (
    AgentToolEvent,
    AgentTrace,
    ConversationSession,
    EvaluationResult,
    EvaluationRun,
)
from app.db.models.audit import AuditEvent, SecurityEvent
from app.db.models.complaints import (
    ClaimAssessment,
    ClaimEvidence,
    ComplaintCase,
    ComplaintMessage,
    DamageClaim,
)
from app.db.models.customers import AccountTier, Address, Customer, CustomerAccount, Workspace
from app.db.models.financial import (
    ApprovalEvent,
    ApprovalRequest,
    FinancialLedgerEntry,
    IdempotencyRecord,
    PaymentRecord,
    RefundItem,
    RefundRequest,
    RefundTransaction,
    TransactionEvent,
)
from app.db.models.orders import Order, OrderItem, ProductSnapshot, Shipment, ShipmentEvent
from app.db.models.policy import (
    PolicyClause,
    PolicyDocument,
    PolicyRelationship,
    PolicyRetrievalMetadata,
    PolicyVersion,
)

__all__ = [
    "AccountTier",
    "Address",
    "AgentToolEvent",
    "AgentTrace",
    "ApprovalEvent",
    "ApprovalRequest",
    "AuditEvent",
    "ClaimAssessment",
    "ClaimEvidence",
    "ComplaintCase",
    "ComplaintMessage",
    "ConversationSession",
    "Customer",
    "CustomerAccount",
    "DamageClaim",
    "EvaluationResult",
    "EvaluationRun",
    "FinancialLedgerEntry",
    "IdempotencyRecord",
    "Order",
    "OrderItem",
    "PaymentRecord",
    "PolicyClause",
    "PolicyDocument",
    "PolicyRelationship",
    "PolicyRetrievalMetadata",
    "PolicyVersion",
    "ProductSnapshot",
    "RefundItem",
    "RefundRequest",
    "RefundTransaction",
    "SecurityEvent",
    "Shipment",
    "ShipmentEvent",
    "TransactionEvent",
    "Workspace",
]
