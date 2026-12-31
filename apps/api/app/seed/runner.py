"""Seed entry points: idempotent seeding, explicit reset, and reproducibility fingerprints."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.db.models import AuditEvent, Workspace
from app.domain.enums import ActorType
from app.domain.ids import stable_id
from app.seed.builder import build_workspace, ensure_reference_data, seed_checksum
from app.seed.scenarios import SEED_VERSION, TEMPLATE_SLUG


class SeedConflictError(RuntimeError):
    """The workspace exists but was built from a different seed definition."""


@dataclass(frozen=True)
class SeedResult:
    workspace_slug: str
    created: bool
    checksum: str


def purge_workspace(session: Session, slug: str) -> bool:
    """Delete a workspace and everything in it. Append-only tables allow DELETE only while
    ``opsledger.allow_purge`` is on (SET LOCAL, so only for this transaction) and only when
    the session logged in as the schema owner; the runtime role is refused."""
    ws = session.scalar(select(Workspace).where(Workspace.slug == slug))
    if ws is None:
        return False
    session.execute(text("SET LOCAL opsledger.allow_purge = 'on'"))
    session.delete(ws)
    session.flush()
    session.execute(text("SET LOCAL opsledger.allow_purge = 'off'"))
    return True


def seed_template(
    session: Session, *, reset: bool = False, slug: str = TEMPLATE_SLUG
) -> SeedResult:
    """Create the template workspace once. Re-running is a no-op; nothing is duplicated."""
    checksum = seed_checksum(SEED_VERSION)
    existing = session.scalar(select(Workspace).where(Workspace.slug == slug))
    if existing is not None and not reset:
        if existing.seed_checksum != checksum:
            raise SeedConflictError(
                f"workspace {slug!r} was seeded from a different definition "
                f"({existing.seed_version}); re-run with --reset to rebuild it"
            )
        ensure_reference_data(session)
        return SeedResult(slug, created=False, checksum=checksum)
    if existing is not None:
        purge_workspace(session, slug)
    build_workspace(session, slug=slug, seed_version=SEED_VERSION)
    session.add(
        AuditEvent(
            workspace_id=stable_id("workspace", slug),
            event_type="WORKSPACE_SEEDED",
            actor_type=ActorType.SYSTEM.value,
            actor_id="seed",
            entity_type="workspace",
            entity_id=slug,
            payload={"seed_version": SEED_VERSION, "checksum": checksum, "reset": reset},
            occurred_at=utcnow(),
        )
    )
    session.flush()
    return SeedResult(slug, created=True, checksum=checksum)


# Columns that legitimately differ between two identical seeds.
VOLATILE_COLUMNS = ("created_at", "updated_at", "entry_sequence", "indexed_at")
# The seed never writes the simulator's tables; they only hold what happens afterwards.
UNFINGERPRINTED_TABLES = frozenset(
    {"alembic_version", "audit_events", "provider_calls", "provider_transactions"}
)


def database_fingerprint(session: Session) -> dict[str, str]:
    """SHA-256 per table over every row (as JSON, volatile columns removed, ordered by id)."""
    tables = session.scalars(
        text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name"
        )
    ).all()
    strip = " ".join(f"- '{c}'" for c in VOLATILE_COLUMNS)
    result: dict[str, str] = {}
    for table in tables:
        if table in UNFINGERPRINTED_TABLES:
            continue
        rows = session.scalars(
            text(
                f"SELECT (to_jsonb(t) {strip})::text FROM {table} t "  # noqa: S608 (catalog names)
                "ORDER BY 1"
            )
        ).all()
        digest = hashlib.sha256("\n".join(rows).encode()).hexdigest()
        result[table] = f"{len(rows)}:{digest}"
    return result
