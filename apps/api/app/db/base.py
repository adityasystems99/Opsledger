"""Declarative base, shared column types and mixins.

Conventions used by every model:

- Primary keys are UUIDs. Seed rows use deterministic uuid5 values so that seeding is
  reproducible; application rows use uuid4.
- Timestamps are ``timestamptz`` and always written in UTC.
- Money is ``NUMERIC(14, 2)`` mapped to ``decimal.Decimal``. Floats never touch money.
- Every constraint has a stable name (see ``NAMING_CONVENTION``) so migrations can refer to it.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any

from sqlalchemy import DateTime, MetaData, Numeric, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# 12 digits before the decimal point: up to 999,999,999,999.99 INR.
MONEY = Numeric(14, 2, asdecimal=True)
CURRENCY_CODE = String(3)

Money = Annotated[Decimal, mapped_column(MONEY)]
UUIDPk = Annotated[
    uuid.UUID,
    mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    ),
]
JSONDict = Annotated[dict[str, Any], mapped_column(JSONB)]


# Table comment for append-only tables; the triggers themselves are in migration 0007.
APPEND_ONLY: dict[str, Any] = {"comment": "Append-only: UPDATE and DELETE are blocked"}


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {
        uuid.UUID: UUID(as_uuid=True),
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
        Decimal: MONEY,
    }


class CreatedAtMixin:
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), default=utcnow)


class TimestampMixin(CreatedAtMixin):
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), default=utcnow, onupdate=utcnow
    )
