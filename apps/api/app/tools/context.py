"""Who a tool call acts for. Built by the server from the authenticated session; none of
these values can be supplied, changed or read by a language model."""

from __future__ import annotations

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    workspace_id: uuid.UUID
    account_id: uuid.UUID
    case_id: uuid.UUID | None = None
    session_id: uuid.UUID | None = None

    @property
    def actor_id(self) -> str:
        return f"account:{self.account_id}"
