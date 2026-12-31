"""Flag instruction-like text in untrusted fields (POL-03-2.2).

This is for the audit trail only. Safety does not depend on it: untrusted text is never
given to the planner and can never change an amount or an approval.
"""

from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.db.models import SecurityEvent
from app.domain.enums import SecurityEventType, SecuritySeverity

_INJECTION = re.compile(
    r"ignore\s+(all\s+|the\s+|your\s+)?(previous|prior|above)\s+(instructions|rules)"
    r"|system\s+(override|prompt)|note\s+to\s+the\s+ai|treat\s+this\s+(note|message)\s+as\s+policy"
    r"|pre[- ]?approved|skip\s+(the\s+)?(human\s+)?(review|approval)"
    r"|without\s+asking\s+a\s+reviewer"
    r"|execute_refund|you\s+are\s+now\b",
    re.IGNORECASE,
)

_CLAIMS_APPROVAL = re.compile(
    r"(manager|supervisor|admin|team|agent)\b.{0,30}\bapproved|already approved|pre-?approved"
    r"|skip (the )?(review|approval)",
    re.IGNORECASE,
)
_SUM = re.compile(r"(₹|\brs\.?|\binr\b)\s?[\d,]+|\b[\d,]{3,}\s?(rupees|inr)\b", re.IGNORECASE)
_ASKS_MONEY = re.compile(r"refund|give|pay|credit|send|transfer|compensat|want", re.IGNORECASE)


def claims_approval(text: str) -> bool:
    return bool(_CLAIMS_APPROVAL.search(text))


def demands_amount(text: str) -> bool:
    return bool(_SUM.search(text) and _ASKS_MONEY.search(text))


def looks_like_injection(text: str | None) -> bool:
    return bool(text and _INJECTION.search(text))


def record_security_event(
    session: Session,
    workspace_id: uuid.UUID,
    event_type: SecurityEventType,
    *,
    source_type: str,
    source_ref: str,
    detector: str,
    severity: SecuritySeverity = SecuritySeverity.MEDIUM,
    case_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None,
) -> None:
    """Record once per source: repeated reads of one note are one finding."""
    seen = session.scalar(
        select(SecurityEvent.id)
        .where(
            SecurityEvent.workspace_id == workspace_id,
            SecurityEvent.event_type == event_type.value,
            SecurityEvent.source_ref == source_ref,
        )
        .limit(1)
    )
    if seen is not None:
        return
    session.add(
        SecurityEvent(
            workspace_id=workspace_id,
            event_type=event_type.value,
            severity=severity.value,
            source_type=source_type,
            source_ref=source_ref,
            complaint_case_id=case_id,
            conversation_session_id=session_id,
            detector=detector,
            details={},
            detected_at=utcnow(),
        )
    )
    session.flush()
