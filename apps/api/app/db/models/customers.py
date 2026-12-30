"""Workspace, customer and account domain."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPk
from app.domain.enums import (
    AccountStatus,
    AccountTierCode,
    RegionCode,
    WorkspaceKind,
    check_in,
)


class Workspace(TimestampMixin, Base):
    """Isolation boundary for customer data.

    The seed creates one TEMPLATE workspace. Later phases copy it per demo visitor and per
    evaluation case, so reviewers and test cases cannot interfere with each other. Policy
    documents are global and shared by all workspaces.
    """

    __tablename__ = "workspaces"
    __table_args__ = (
        CheckConstraint(check_in("kind", WorkspaceKind), name="kind_valid"),
        CheckConstraint("kind <> 'TEMPLATE' OR expires_at IS NULL", name="template_never_expires"),
    )

    id: Mapped[UUIDPk]
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(16))
    # Frozen "today" used for policy windows, so demo scenarios behave the same every day.
    business_date: Mapped[date] = mapped_column(Date)
    chaos_enabled: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    seed_version: Mapped[str | None] = mapped_column(String(32))
    seed_checksum: Mapped[str | None] = mapped_column(String(64))
    expires_at: Mapped[datetime | None]


class AccountTier(Base):
    """Reference data. The benefits of each tier live in policy POL-06, not here."""

    __tablename__ = "account_tiers"
    __table_args__ = (
        CheckConstraint(check_in("code", AccountTierCode), name="code_valid"),
        CheckConstraint("min_trailing_year_spend >= 0", name="min_spend_non_negative"),
    )

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    rank: Mapped[int] = mapped_column(Integer, unique=True)
    min_trailing_year_spend: Mapped[Decimal]
    description: Mapped[str] = mapped_column(Text)


class Customer(TimestampMixin, Base):
    """A person. All identities in this project are fictional."""

    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("workspace_id", "customer_ref"),
        UniqueConstraint("workspace_id", "email"),
        CheckConstraint("email LIKE '%@example.%'", name="email_is_fictional"),
    )

    id: Mapped[UUIDPk]
    # Indexed by the unique constraints that start with workspace_id.
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    customer_ref: Mapped[str] = mapped_column(String(32))
    full_name: Mapped[str] = mapped_column(String(128))
    email: Mapped[str] = mapped_column(String(254))
    phone: Mapped[str] = mapped_column(String(32))


class CustomerAccount(TimestampMixin, Base):
    """A commerce account owned by a customer. Carries the loyalty tier."""

    __tablename__ = "customer_accounts"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("workspace_id", "account_number"),
        ForeignKeyConstraint(
            ["workspace_id", "customer_id"],
            ["customers.workspace_id", "customers.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(check_in("status", AccountStatus), name="status_valid"),
    )

    id: Mapped[UUIDPk]
    # Indexed by the unique constraints that start with workspace_id.
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    customer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    account_number: Mapped[str] = mapped_column(String(32))
    tier_code: Mapped[str] = mapped_column(ForeignKey("account_tiers.code"), index=True)
    status: Mapped[str] = mapped_column(String(16))
    opened_at: Mapped[datetime]
    # UNTRUSTED: free text entered by support staff from customer statements. Never an
    # instruction source for the agent. See app/security/taint.py.
    support_note: Mapped[str | None] = mapped_column(
        Text, comment="UNTRUSTED free text; never an instruction source"
    )


class Address(TimestampMixin, Base):
    """Delivery address. Treated as immutable: a change creates a new row, so orders keep
    the address they shipped to."""

    __tablename__ = "addresses"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        ForeignKeyConstraint(
            ["workspace_id", "customer_id"],
            ["customers.workspace_id", "customers.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(check_in("region_code", RegionCode), name="region_valid"),
        CheckConstraint("country_code = 'IN'", name="country_supported"),
        CheckConstraint("postal_code ~ '^[1-9][0-9]{5}$'", name="postal_code_format"),
    )

    id: Mapped[UUIDPk]
    # Indexed by the unique constraints that start with workspace_id.
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    customer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    label: Mapped[str] = mapped_column(String(32))
    line1: Mapped[str] = mapped_column(String(200))
    line2: Mapped[str | None] = mapped_column(String(200))
    city: Mapped[str] = mapped_column(String(100))
    state_code: Mapped[str] = mapped_column(String(8))
    postal_code: Mapped[str] = mapped_column(String(6))
    country_code: Mapped[str] = mapped_column(String(2), server_default="IN", default="IN")
    region_code: Mapped[str] = mapped_column(String(16))
