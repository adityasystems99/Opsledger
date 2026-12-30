"""Policy domain: documents, versions, clauses, relationships and retrieval metadata.

History is never overwritten. ``policy_documents``, ``policy_versions``, ``policy_clauses``
and ``policy_relationships`` are append-only (a trigger blocks UPDATE and DELETE). A
changed rule is a new version with new clauses that SUPERSEDE the old ones from a stated
date. Embeddings live in ``policy_retrieval_metadata``, so re-indexing never touches a
clause.

Time is bitemporal:

- valid time: ``effective_from`` / ``effective_to`` (business dates the rule governs;
  ``effective_to`` is exclusive and NULL means open-ended);
- transaction time: ``recorded_at`` (when this system learned the rule).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import APPEND_ONLY, Base, CreatedAtMixin, UUIDPk
from app.domain.enums import (
    ALL,
    AccountTierCode,
    ConflictResolution,
    PolicyRelationshipType,
    PolicyVersionKind,
    ProductCategory,
    RefundReason,
    RegionCode,
    check_in,
)

EMBEDDING_DIMENSIONS = 384  # BAAI/bge-small-en-v1.5
NO_EMBEDDING_MODEL = "none"


def _scope_check(column: str, enum: type[Any]) -> str:
    return f"{column} = '{ALL}' OR {check_in(column, enum)}"


class PolicyDocument(CreatedAtMixin, Base):
    __tablename__ = "policy_documents"
    __table_args__ = (
        CheckConstraint("document_id ~ '^POL-[0-9]{2}$'", name="document_id_format"),
        APPEND_ONLY,
    )

    id: Mapped[UUIDPk]
    document_id: Mapped[str] = mapped_column(String(16), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    owner_team: Mapped[str] = mapped_column(String(100))
    source_path: Mapped[str] = mapped_column(String(200))


class PolicyVersion(CreatedAtMixin, Base):
    __tablename__ = "policy_versions"
    __table_args__ = (
        UniqueConstraint("policy_document_id", "version_number"),
        UniqueConstraint("id", "policy_document_id"),
        CheckConstraint(check_in("version_kind", PolicyVersionKind), name="version_kind_valid"),
        CheckConstraint("version_number >= 1", name="version_number_positive"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from", name="effective_range_valid"
        ),
        CheckConstraint("source_sha256 ~ '^[0-9a-f]{64}$'", name="source_sha256_format"),
        APPEND_ONLY,
    )

    id: Mapped[UUIDPk]
    policy_document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("policy_documents.id"), index=True
    )
    version_number: Mapped[int] = mapped_column(SmallInteger)
    version_label: Mapped[str] = mapped_column(String(64))
    version_kind: Mapped[str] = mapped_column(String(16))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    published_on: Mapped[date] = mapped_column(Date)
    recorded_at: Mapped[datetime]
    change_summary: Mapped[str] = mapped_column(Text)
    # SHA-256 of this version's section of the source file, to detect silent edits.
    source_sha256: Mapped[str] = mapped_column(String(64))


class PolicyClause(CreatedAtMixin, Base):
    """The smallest citable unit of policy.

    ``parameters`` holds the typed values the rules engine will read (for example
    ``{"return_window_days": 30}``). A corpus lint test checks that every parameter value
    also appears in ``content``, so prose and logic cannot drift apart.
    """

    __tablename__ = "policy_clauses"
    __table_args__ = (
        ForeignKeyConstraint(
            ["policy_version_id", "policy_document_id"],
            ["policy_versions.id", "policy_versions.policy_document_id"],
        ),
        CheckConstraint(
            "clause_id ~ '^POL-[0-9]{2}-[A-Z0-9]+(\\.[0-9]+)*$'", name="clause_id_format"
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from", name="effective_range_valid"
        ),
        CheckConstraint("priority BETWEEN 0 AND 100", name="priority_range"),
        CheckConstraint(_scope_check("region", RegionCode), name="region_valid"),
        CheckConstraint(
            _scope_check("applicable_account_tier", AccountTierCode), name="tier_valid"
        ),
        CheckConstraint(_scope_check("product_category", ProductCategory), name="category_valid"),
        CheckConstraint(_scope_check("refund_reason", RefundReason), name="reason_valid"),
        CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="content_sha256_format"),
        CheckConstraint("length(content) > 0", name="content_not_empty"),
        APPEND_ONLY,
    )

    id: Mapped[UUIDPk]
    clause_id: Mapped[str] = mapped_column(String(32), unique=True)
    policy_document_id: Mapped[uuid.UUID] = mapped_column(index=True)
    policy_version_id: Mapped[uuid.UUID] = mapped_column(index=True)
    section: Mapped[str] = mapped_column(String(32))
    heading: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    content_sha256: Mapped[str] = mapped_column(String(64))
    effective_from: Mapped[date] = mapped_column(Date, index=True)
    effective_to: Mapped[date | None] = mapped_column(Date)
    recorded_at: Mapped[datetime]
    priority: Mapped[int] = mapped_column(SmallInteger)
    region: Mapped[str] = mapped_column(String(16))
    applicable_account_tier: Mapped[str] = mapped_column(String(16))
    product_category: Mapped[str] = mapped_column(String(32))
    refund_reason: Mapped[str] = mapped_column(String(24))
    parameters: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))


class PolicyRelationship(CreatedAtMixin, Base):
    """Directed edge between clauses.

    SUPERSEDES: source replaces target from ``effective_from`` (for business dates on or
    after it); the target stays valid for earlier dates. CONFLICTS_WITH: both can apply to
    the same case; ``resolution`` records how precedence (POL-10 section 2) settles it.
    """

    __tablename__ = "policy_relationships"
    __table_args__ = (
        UniqueConstraint("source_clause_id", "target_clause_id", "relationship_type"),
        CheckConstraint(check_in("relationship_type", PolicyRelationshipType), name="type_valid"),
        CheckConstraint(
            check_in("resolution", ConflictResolution, nullable=True), name="resolution_valid"
        ),
        CheckConstraint("source_clause_id <> target_clause_id", name="no_self_reference"),
        CheckConstraint(
            "relationship_type <> 'SUPERSEDES' OR effective_from IS NOT NULL",
            name="supersession_has_date",
        ),
        CheckConstraint(
            "(relationship_type = 'CONFLICTS_WITH') = (resolution IS NOT NULL)",
            name="resolution_only_for_conflicts",
        ),
        APPEND_ONLY,
    )

    id: Mapped[UUIDPk]
    source_clause_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("policy_clauses.id"), index=True)
    target_clause_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("policy_clauses.id"), index=True)
    relationship_type: Mapped[str] = mapped_column(String(16))
    effective_from: Mapped[date | None] = mapped_column(Date)
    resolution: Mapped[str | None] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(Text)
    recorded_at: Mapped[datetime]


class PolicyRetrievalMetadata(CreatedAtMixin, Base):
    """Index data for one clause under one embedding model.

    Written only by the explicit indexing command, never at application start. The
    ``none`` model row has no vector and serves keyword retrieval when embeddings are
    unavailable. Re-indexing with the same model and text is a no-op; different text
    means the clause changed, which ingestion forbids.
    """

    __tablename__ = "policy_retrieval_metadata"
    __table_args__ = (
        UniqueConstraint("policy_clause_id", "embedding_model"),
        CheckConstraint(
            f"(embedding IS NULL) = (embedding_model = '{NO_EMBEDDING_MODEL}')",
            name="embedding_iff_model",
        ),
        CheckConstraint(
            "embedding_dimensions IS NULL OR embedding_dimensions > 0", name="dimensions_positive"
        ),
        CheckConstraint("text_sha256 ~ '^[0-9a-f]{64}$'", name="text_sha256_format"),
    )

    id: Mapped[UUIDPk]
    policy_clause_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("policy_clauses.id", ondelete="CASCADE"), index=True
    )
    index_text: Mapped[str] = mapped_column(Text)
    text_sha256: Mapped[str] = mapped_column(String(64))
    token_count: Mapped[int] = mapped_column(Integer)
    embedding_model: Mapped[str] = mapped_column(String(100))
    embedding_model_version: Mapped[str | None] = mapped_column(String(100))
    embedding_dimensions: Mapped[int | None] = mapped_column(SmallInteger)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    indexer_version: Mapped[str] = mapped_column(String(32))
    indexed_at: Mapped[datetime]
