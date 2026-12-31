"""Private copies of the seed data, one per demo visitor or evaluation case."""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy.orm import Session, sessionmaker

from app.audit import audit
from app.db.base import utcnow
from app.db.session import session_scope
from app.domain.enums import ActorType, WorkspaceKind
from app.seed.builder import build_workspace
from app.seed.scenarios import SEED_VERSION

LIFETIME = timedelta(hours=24)


def create_workspace(
    factory: sessionmaker[Session],
    kind: WorkspaceKind = WorkspaceKind.DEMO,
    *,
    chaos_enabled: bool = False,
) -> uuid.UUID:
    slug = f"{kind.value.lower()[:4]}-{uuid.uuid4().hex[:12]}"
    with session_scope(factory) as session:
        workspace = build_workspace(
            session,
            slug=slug,
            seed_version=SEED_VERSION,
            kind=kind,
            chaos_enabled=chaos_enabled,
            expires_at=utcnow() + LIFETIME,
        )
        audit(
            session, workspace.id, "WORKSPACE_CREATED", actor_type=ActorType.SYSTEM,
            actor_id="workspaces", entity_type="workspace", entity_id=slug,
        )  # fmt: skip
        return workspace.id
