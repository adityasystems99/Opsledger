"""Private copies of the seed data, one per demo visitor or evaluation case."""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.audit import audit
from app.db.base import utcnow
from app.db.models import SecurityEvent, Workspace
from app.db.session import session_scope
from app.domain.enums import ActorType, WorkspaceKind
from app.seed.builder import build_workspace
from app.seed.runner import purge_workspace
from app.seed.scenarios import SEED_VERSION

LIFETIME = timedelta(hours=24)
PURGE_BATCH = 5


def purge_expired(owner: sessionmaker[Session], limit: int = PURGE_BATCH) -> int:
    """Delete the oldest expired demo copies and return how many went.

    ``owner`` must log in as the schema owner. Audit events stay, detached from the deleted
    copy. A copy that recorded a security event is kept: those records are never removed.
    """
    flagged = select(SecurityEvent.id).where(SecurityEvent.workspace_id == Workspace.id)
    with session_scope(owner) as session:
        slugs = session.scalars(
            select(Workspace.slug)
            .where(
                Workspace.kind == WorkspaceKind.DEMO.value,
                Workspace.expires_at <= utcnow(),
                ~flagged.exists(),
            )
            .order_by(Workspace.expires_at)
            .limit(limit)
        ).all()
        for slug in slugs:
            purge_workspace(session, slug)
    return len(slugs)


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
