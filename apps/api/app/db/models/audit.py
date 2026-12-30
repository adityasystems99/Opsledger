"""Security and audit domain (approvals live in financial.py next to refunds)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import APPEND_ONLY, Base, CreatedAtMixin, UUIDPk
from app.domain.enums import ActorType, SecurityEventType, SecuritySeverity, check_in


class SecurityEvent(CreatedAtMixin, Base):
    """Append-only record of a suspected attack or a rejected unsafe action."""

    __tablename__ = "security_events"
    __table_args__ = (
        CheckConstraint(check_in("event_type", SecurityEventType), name="event_type_valid"),
        CheckConstraint(check_in("severity", SecuritySeverity), name="severity_valid"),
        APPEND_ONLY,
    )

    id: Mapped[UUIDPk]
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"), index=True
    )
    event_type: Mapped[str] = mapped_column(String(40), index=True)
    severity: Mapped[str] = mapped_column(String(8))
    # Where the suspicious content or action came from, e.g. "orders.customer_notes".
    source_type: Mapped[str] = mapped_column(String(40))
    source_ref: Mapped[str] = mapped_column(String(200))
    complaint_case_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("complaint_cases.id", ondelete="SET NULL"), index=True
    )
    conversation_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversation_sessions.id", ondelete="SET NULL"), index=True
    )
    detector: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    detected_at: Mapped[datetime]


class AuditEvent(CreatedAtMixin, Base):
    """Append-only audit trail. ``sequence`` gives a total order.

    A hash chain over these rows is added in Phase 4; until then the table is append-only
    (trigger) but not tamper-evident.
    """

    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint(check_in("actor_type", ActorType), name="actor_type_valid"),
        APPEND_ONLY,
    )

    id: Mapped[UUIDPk]
    sequence: Mapped[int] = mapped_column(BigInteger, Identity(always=True), unique=True)
    # NULL for global events such as policy ingestion.
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="SET NULL"), index=True
    )
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    actor_type: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[str] = mapped_column(String(64))
    entity_type: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    occurred_at: Mapped[datetime]
