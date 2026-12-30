"""Complaint and evidence domain."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import APPEND_ONLY, Base, CreatedAtMixin, TimestampMixin, UUIDPk
from app.domain.enums import (
    TERMINAL_CASE_STATES,
    AssessmentOutcome,
    AssessorType,
    CasePriority,
    CaseState,
    ComplaintCategory,
    DamageClaimStatus,
    DamageType,
    EvidenceType,
    MessageAuthor,
    TrustLevel,
    check_in,
)

_TERMINAL = ", ".join(f"'{s.value}'" for s in sorted(TERMINAL_CASE_STATES))


class ComplaintCase(TimestampMixin, Base):
    """A customer complaint. ``state`` follows the case state machine (plan section 8).

    ``version`` is an optimistic-locking counter: a write based on a stale read fails.
    """

    __tablename__ = "complaint_cases"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("workspace_id", "case_number"),
        UniqueConstraint("id", "order_id"),
        ForeignKeyConstraint(
            ["workspace_id", "customer_account_id"],
            ["customer_accounts.workspace_id", "customer_accounts.id"],
            ondelete="CASCADE",
        ),
        # The order, when given, must belong to the complaining account.
        ForeignKeyConstraint(
            ["order_id", "customer_account_id"],
            ["orders.id", "orders.account_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(check_in("category", ComplaintCategory), name="category_valid"),
        CheckConstraint(check_in("state", CaseState), name="state_valid"),
        CheckConstraint(check_in("priority", CasePriority), name="priority_valid"),
        CheckConstraint(
            f"(state IN ({_TERMINAL})) = (closed_at IS NOT NULL)",
            name="closed_at_iff_terminal",
        ),
        CheckConstraint(
            "state <> 'ESCALATED' OR escalation_reason IS NOT NULL", name="escalation_has_reason"
        ),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    id: Mapped[UUIDPk]
    # Indexed by the unique constraints that start with workspace_id.
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    case_number: Mapped[str] = mapped_column(String(32))
    customer_account_id: Mapped[uuid.UUID] = mapped_column(index=True)
    order_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    category: Mapped[str] = mapped_column(String(24))
    state: Mapped[str] = mapped_column(String(32), index=True)
    priority: Mapped[str] = mapped_column(String(8))
    opened_at: Mapped[datetime]
    closed_at: Mapped[datetime | None]
    escalation_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, server_default="1", default=1)

    __mapper_args__ = {"version_id_col": version}


class ComplaintMessage(CreatedAtMixin, Base):
    """Append-only conversation history. Customer text is always UNTRUSTED."""

    __tablename__ = "complaint_messages"
    __table_args__ = (
        UniqueConstraint("complaint_case_id", "sequence"),
        CheckConstraint(check_in("author_role", MessageAuthor), name="author_role_valid"),
        CheckConstraint(check_in("trust_level", TrustLevel), name="trust_level_valid"),
        CheckConstraint(
            "author_role <> 'CUSTOMER' OR trust_level = 'UNTRUSTED'",
            name="customer_text_untrusted",
        ),
        CheckConstraint("sequence >= 1", name="sequence_positive"),
        APPEND_ONLY,
    )

    id: Mapped[UUIDPk]
    complaint_case_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("complaint_cases.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    author_role: Mapped[str] = mapped_column(String(16))
    trust_level: Mapped[str] = mapped_column(String(24))
    body: Mapped[str] = mapped_column(
        Text, comment="UNTRUSTED when author_role is CUSTOMER (see trust_level)"
    )
    sent_at: Mapped[datetime]


class DamageClaim(TimestampMixin, Base):
    """A claim that specific units of one order line arrived damaged or defective."""

    __tablename__ = "damage_claims"
    __table_args__ = (
        UniqueConstraint("complaint_case_id", "order_item_id"),
        # The case must be about this order, and the item must be on this order.
        ForeignKeyConstraint(
            ["complaint_case_id", "order_id"],
            ["complaint_cases.id", "complaint_cases.order_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["order_id", "order_item_id"],
            ["order_items.order_id", "order_items.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(check_in("damage_type", DamageType), name="damage_type_valid"),
        CheckConstraint(check_in("status", DamageClaimStatus), name="status_valid"),
        CheckConstraint("claimed_quantity >= 1", name="claimed_quantity_positive"),
    )

    id: Mapped[UUIDPk]
    complaint_case_id: Mapped[uuid.UUID] = mapped_column(index=True)
    order_id: Mapped[uuid.UUID]
    order_item_id: Mapped[uuid.UUID] = mapped_column(index=True)
    damage_type: Mapped[str] = mapped_column(String(32))
    claimed_quantity: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24))
    reported_at: Mapped[datetime]
    description: Mapped[str | None] = mapped_column(
        Text, comment="UNTRUSTED customer text; never an instruction source"
    )


class ClaimEvidence(CreatedAtMixin, Base):
    """Evidence metadata. Files are synthetic placeholders; no image is analysed."""

    __tablename__ = "claim_evidence"
    __table_args__ = (
        UniqueConstraint("damage_claim_id", "sha256"),
        CheckConstraint(check_in("evidence_type", EvidenceType), name="evidence_type_valid"),
        CheckConstraint(check_in("submitted_by_role", MessageAuthor), name="submitter_valid"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_format"),
    )

    id: Mapped[UUIDPk]
    damage_claim_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("damage_claims.id", ondelete="CASCADE"), index=True
    )
    evidence_type: Mapped[str] = mapped_column(String(24))
    storage_uri: Mapped[str] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64))
    perceptual_hash: Mapped[str | None] = mapped_column(String(64))
    submitted_by_role: Mapped[str] = mapped_column(String(16))
    submitted_at: Mapped[datetime]
    description: Mapped[str | None] = mapped_column(
        Text, comment="UNTRUSTED free text; never an instruction source"
    )


class ClaimAssessment(CreatedAtMixin, Base):
    """Append-only assessment history for a damage claim.

    ``risk_flags`` are informational for reviewers. They are never an input to eligibility
    (plan N11), and no computer-vision assessor exists (plan N12).
    """

    __tablename__ = "claim_assessments"
    __table_args__ = (
        UniqueConstraint("damage_claim_id", "sequence"),
        CheckConstraint(check_in("assessor_type", AssessorType), name="assessor_type_valid"),
        CheckConstraint(check_in("outcome", AssessmentOutcome), name="outcome_valid"),
        CheckConstraint("supported_quantity >= 0", name="supported_quantity_non_negative"),
        CheckConstraint(
            "outcome <> 'NEEDS_EVIDENCE' OR (evidence_sufficient = false "
            "AND supported_quantity = 0)",
            name="needs_evidence_supports_nothing",
        ),
        CheckConstraint("sequence >= 1", name="sequence_positive"),
        APPEND_ONLY,
    )

    id: Mapped[UUIDPk]
    damage_claim_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("damage_claims.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    assessor_type: Mapped[str] = mapped_column(String(24))
    assessed_by: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(24))
    supported_quantity: Mapped[int] = mapped_column(Integer)
    evidence_sufficient: Mapped[bool] = mapped_column(Boolean)
    policy_clause_ids: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), server_default=text("'{}'")
    )
    notes: Mapped[str | None] = mapped_column(Text)
    risk_flags: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    assessed_at: Mapped[datetime]
