"""Append an audit event."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.db.models import AuditEvent
from app.domain.enums import ActorType


def audit(
    session: Session,
    workspace_id: uuid.UUID,
    event_type: str,
    *,
    actor_type: ActorType,
    actor_id: str,
    entity_type: str,
    entity_id: str,
    payload: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditEvent(
            workspace_id=workspace_id,
            event_type=event_type,
            actor_type=actor_type.value,
            actor_id=actor_id,
            entity_type=entity_type,
            entity_id=entity_id,
            payload=payload or {},
            occurred_at=utcnow(),
        )
    )
    session.flush()
