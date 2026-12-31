"""The payment and logistics simulator's own records. No real provider is ever called.

They stand for a system outside OpsLedger, so they are written in their own transactions:
a refund can succeed here even when the response to us is lost.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, UUIDPk

_OPERATIONS = "operation IN ('REFUND', 'CANCEL_SHIPMENT')"


class ProviderTransaction(CreatedAtMixin, Base):
    """Money or a cancellation the simulator actually carried out, once per key."""

    __tablename__ = "provider_transactions"
    __table_args__ = (
        CheckConstraint(_OPERATIONS, name="operation_valid"),
        CheckConstraint("amount IS NULL OR (amount > 0 AND amount <> 'NaN')", name="amount_valid"),
    )

    id: Mapped[UUIDPk]
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    operation: Mapped[str] = mapped_column(String(16))
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True)
    reference: Mapped[str] = mapped_column(String(64), unique=True)
    amount: Mapped[Decimal | None]


class ProviderCall(CreatedAtMixin, Base):
    """Every request the simulator received, including the ones it failed."""

    __tablename__ = "provider_calls"
    __table_args__ = (
        CheckConstraint(_OPERATIONS, name="operation_valid"),
        CheckConstraint("outcome IN ('OK', 'HTTP_503', 'TIMEOUT')", name="outcome_valid"),
    )

    id: Mapped[UUIDPk]
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    operation: Mapped[str] = mapped_column(String(16))
    idempotency_key: Mapped[str] = mapped_column(String(128), index=True)
    outcome: Mapped[str] = mapped_column(String(16))
