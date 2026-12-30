"""Agent and observability domain. Tables exist now; the agent arrives in Phase 5."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPk
from app.domain.enums import (
    EvalCaseStatus,
    EvalGroup,
    EvalMode,
    EvalRunStatus,
    SessionRole,
    SessionStatus,
    ToolEventStatus,
    ToolName,
    TraceStatus,
    check_in,
)


class ConversationSession(TimestampMixin, Base):
    __tablename__ = "conversation_sessions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "customer_account_id"],
            ["customer_accounts.workspace_id", "customer_accounts.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(check_in("persona_role", SessionRole), name="persona_role_valid"),
        CheckConstraint(check_in("status", SessionStatus), name="status_valid"),
        CheckConstraint(
            "persona_role <> 'CUSTOMER' OR customer_account_id IS NOT NULL",
            name="customer_session_has_account",
        ),
        CheckConstraint("turn_count >= 0", name="turn_count_non_negative"),
    )

    id: Mapped[UUIDPk]
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    customer_account_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    complaint_case_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("complaint_cases.id", ondelete="SET NULL"), index=True
    )
    persona_role: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime]
    last_activity_at: Mapped[datetime]
    turn_count: Mapped[int] = mapped_column(Integer, server_default="0", default=0)


class AgentTrace(TimestampMixin, Base):
    """One conversation turn: model calls, step count, tokens and latency."""

    __tablename__ = "agent_traces"
    __table_args__ = (
        UniqueConstraint("conversation_session_id", "turn_number"),
        CheckConstraint(check_in("status", TraceStatus), name="status_valid"),
        CheckConstraint(
            "turn_number >= 1 AND step_count >= 0 AND model_call_count >= 0 "
            "AND prompt_tokens >= 0 AND completion_tokens >= 0",
            name="counters_non_negative",
        ),
        CheckConstraint("ended_at IS NULL OR ended_at >= started_at", name="end_after_start"),
    )

    id: Mapped[UUIDPk]
    conversation_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversation_sessions.id", ondelete="CASCADE"), index=True
    )
    complaint_case_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("complaint_cases.id", ondelete="SET NULL"), index=True
    )
    turn_number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24))
    model_id: Mapped[str | None] = mapped_column(String(100))
    step_count: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    model_call_count: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    prompt_tokens: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]
    details: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))


class AgentToolEvent(CreatedAtMixin, Base):
    """A tool call requested by the model. The CHECK constraint admits only the three
    exposed tools, so even a logging bug cannot record a fourth."""

    __tablename__ = "agent_tool_events"
    __table_args__ = (
        UniqueConstraint("agent_trace_id", "sequence"),
        CheckConstraint(check_in("tool_name", ToolName), name="tool_name_is_exposed_tool"),
        CheckConstraint(check_in("status", ToolEventStatus), name="status_valid"),
        CheckConstraint("sequence >= 1", name="sequence_positive"),
        CheckConstraint("ended_at >= started_at", name="end_after_start"),
    )

    id: Mapped[UUIDPk]
    agent_trace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_traces.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    tool_name: Mapped[str] = mapped_column(String(32))
    arguments: Mapped[dict[str, Any]]
    result: Mapped[dict[str, Any] | None]
    status: Mapped[str] = mapped_column(String(16))
    error_code: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime]
    latency_ms: Mapped[int] = mapped_column(Integer)


class EvaluationRun(CreatedAtMixin, Base):
    __tablename__ = "evaluation_runs"
    __table_args__ = (
        CheckConstraint(check_in("mode", EvalMode), name="mode_valid"),
        CheckConstraint(check_in("status", EvalRunStatus), name="status_valid"),
        CheckConstraint("total_cases = passed + failed + pending + errored", name="counts_add_up"),
        CheckConstraint(
            "passed >= 0 AND failed >= 0 AND pending >= 0 AND errored >= 0",
            name="counts_non_negative",
        ),
    )

    id: Mapped[UUIDPk]
    suite: Mapped[str] = mapped_column(String(64))
    mode: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    git_commit: Mapped[str | None] = mapped_column(String(40))
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    total_cases: Mapped[int] = mapped_column(Integer)
    passed: Mapped[int] = mapped_column(Integer)
    failed: Mapped[int] = mapped_column(Integer)
    pending: Mapped[int] = mapped_column(Integer)
    errored: Mapped[int] = mapped_column(Integer)
    settings: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    report_path: Mapped[str | None] = mapped_column(String(300))


class EvaluationResult(CreatedAtMixin, Base):
    __tablename__ = "evaluation_results"
    __table_args__ = (
        UniqueConstraint("evaluation_run_id", "case_id"),
        CheckConstraint(check_in("group_code", EvalGroup), name="group_code_valid"),
        CheckConstraint(check_in("status", EvalCaseStatus), name="status_valid"),
        CheckConstraint("duration_ms >= 0", name="duration_non_negative"),
    )

    id: Mapped[UUIDPk]
    evaluation_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evaluation_runs.id", ondelete="CASCADE"), index=True
    )
    case_id: Mapped[str] = mapped_column(String(16))
    group_code: Mapped[str] = mapped_column(String(1))
    status: Mapped[str] = mapped_column(String(24))
    duration_ms: Mapped[int] = mapped_column(Integer)
    assertions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    error: Mapped[str | None] = mapped_column(Text)
