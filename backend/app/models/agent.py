import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AgentSession(Base):
    """One conversation with the agent. It always belongs to a user inside one workspace."""

    __tablename__ = "agent_sessions"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id"),
        CheckConstraint("status IN ('active', 'working', 'closed')", name="status_valid"),
        Index("ix_agent_sessions_workspace_id_user_id_created_at", "workspace_id", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str | None] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(20), server_default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AgentMessage(Base):
    """A user message or the agent's reply. Only the agent's reply carries statistics."""

    __tablename__ = "agent_messages"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id"),
        # The message must belong to a session in the same workspace.
        ForeignKeyConstraint(
            ["session_id", "workspace_id"],
            ["agent_sessions.id", "agent_sessions.workspace_id"],
        ),
        CheckConstraint("role IN ('user', 'assistant')", name="role_valid"),
        CheckConstraint("char_length(content) BETWEEN 1 AND 8000", name="content_length"),
        CheckConstraint(
            "stop_reason IS NULL OR stop_reason IN "
            "('answered', 'step_limit', 'time_limit', 'context_limit', 'model_error', 'empty_answer')",
            name="stop_reason_valid",
        ),
        CheckConstraint(
            "role = 'assistant' OR (stop_reason IS NULL AND model_calls IS NULL "
            "AND tool_call_count IS NULL AND latency_ms IS NULL)",
            name="user_has_no_stats",
        ),
        CheckConstraint("role = 'user' OR stop_reason IS NOT NULL", name="assistant_has_stop_reason"),
        CheckConstraint(
            "(model_calls IS NULL OR model_calls >= 0) AND (tool_call_count IS NULL OR tool_call_count >= 0) "
            "AND (latency_ms IS NULL OR latency_ms >= 0)",
            name="stats_nonnegative",
        ),
        Index("ix_agent_messages_session_id_created_at", "session_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id"))
    session_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    stop_reason: Mapped[str | None] = mapped_column(String(30))
    model_calls: Mapped[int | None] = mapped_column(Integer)
    tool_call_count: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    chat_model: Mapped[str | None] = mapped_column(String(100))
    prompt_version: Mapped[str | None] = mapped_column(String(80))
    # clock_timestamp() moves on inside one transaction, so messages keep their true order.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("clock_timestamp()")
    )


class AgentToolCall(Base):
    """A record of one tool call. Summaries hold counts and codes only, never document text."""

    __tablename__ = "agent_tool_calls"
    __table_args__ = (
        # The call must belong to a session in the same workspace.
        ForeignKeyConstraint(
            ["session_id", "workspace_id"],
            ["agent_sessions.id", "agent_sessions.workspace_id"],
        ),
        # A NULL approval_request_id is allowed. When there is one, it must be in the same workspace.
        ForeignKeyConstraint(
            ["approval_request_id", "workspace_id"],
            ["approval_requests.id", "approval_requests.workspace_id"],
        ),
        # A NULL message_id is allowed. When there is one, it must be in the same workspace.
        ForeignKeyConstraint(
            ["message_id", "workspace_id"],
            ["agent_messages.id", "agent_messages.workspace_id"],
        ),
        CheckConstraint("status IN ('ok', 'denied', 'invalid', 'error')", name="status_valid"),
        CheckConstraint("status = 'ok' OR error_code IS NOT NULL", name="failure_has_error_code"),
        CheckConstraint("finished_at >= started_at", name="finished_after_started"),
        Index("ix_agent_tool_calls_session_id_started_at", "session_id", "started_at"),
        Index("ix_agent_tool_calls_message_id", "message_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id"))
    session_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    message_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    tool_name: Mapped[str] = mapped_column(String(60))
    arguments_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb")
    )
    result_summary_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(String(20))
    error_code: Mapped[str | None] = mapped_column(String(80))  # a stable code, never text
    approval_request_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))