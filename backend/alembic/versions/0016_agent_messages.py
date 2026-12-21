"""agent messages, and tool calls linked to the message that triggered them

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A session can now be "working" while the agent is thinking.
    op.drop_constraint(op.f("ck_agent_sessions_status_valid"), "agent_sessions", type_="check")
    op.create_check_constraint(
        op.f("ck_agent_sessions_status_valid"),
        "agent_sessions",
        "status IN ('active', 'working', 'closed')",
    )

    op.create_table(
        "agent_messages",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("stop_reason", sa.String(length=30), nullable=True),
        sa.Column("model_calls", sa.Integer(), nullable=True),
        sa.Column("tool_call_count", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("chat_model", sa.String(length=100), nullable=True),
        sa.Column("prompt_version", sa.String(length=80), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False
        ),
        sa.CheckConstraint("role IN ('user', 'assistant')", name=op.f("ck_agent_messages_role_valid")),
        sa.CheckConstraint(
            "char_length(content) BETWEEN 1 AND 8000", name=op.f("ck_agent_messages_content_length")
        ),
        sa.CheckConstraint(
            "stop_reason IS NULL OR stop_reason IN "
            "('answered', 'step_limit', 'time_limit', 'context_limit', 'model_error', 'empty_answer')",
            name=op.f("ck_agent_messages_stop_reason_valid"),
        ),
        sa.CheckConstraint(
            "role = 'assistant' OR (stop_reason IS NULL AND model_calls IS NULL "
            "AND tool_call_count IS NULL AND latency_ms IS NULL)",
            name=op.f("ck_agent_messages_user_has_no_stats"),
        ),
        sa.CheckConstraint(
            "role = 'user' OR stop_reason IS NOT NULL",
            name=op.f("ck_agent_messages_assistant_has_stop_reason"),
        ),
        sa.CheckConstraint(
            "(model_calls IS NULL OR model_calls >= 0) AND (tool_call_count IS NULL OR tool_call_count >= 0) "
            "AND (latency_ms IS NULL OR latency_ms >= 0)",
            name=op.f("ck_agent_messages_stats_nonnegative"),
        ),
        sa.ForeignKeyConstraint(
            ["session_id", "workspace_id"],
            ["agent_sessions.id", "agent_sessions.workspace_id"],
            name=op.f("fk_agent_messages_session_id_agent_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f("fk_agent_messages_workspace_id_workspaces")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_messages")),
        sa.UniqueConstraint("id", "workspace_id", name=op.f("uq_agent_messages_id_workspace_id")),
    )
    op.create_index(
        op.f("ix_agent_messages_session_id_created_at"),
        "agent_messages",
        ["session_id", "created_at"],
        unique=False,
    )

    op.add_column("agent_tool_calls", sa.Column("message_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_agent_tool_calls_message_id_agent_messages"),
        "agent_tool_calls",
        "agent_messages",
        ["message_id", "workspace_id"],
        ["id", "workspace_id"],
    )
    op.create_index(
        op.f("ix_agent_tool_calls_message_id"), "agent_tool_calls", ["message_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_agent_tool_calls_message_id"), table_name="agent_tool_calls")
    op.drop_constraint(
        op.f("fk_agent_tool_calls_message_id_agent_messages"), "agent_tool_calls", type_="foreignkey"
    )
    op.drop_column("agent_tool_calls", "message_id")
    op.drop_index(op.f("ix_agent_messages_session_id_created_at"), table_name="agent_messages")
    op.drop_table("agent_messages")
    op.drop_constraint(op.f("ck_agent_sessions_status_valid"), "agent_sessions", type_="check")
    op.create_check_constraint(
        op.f("ck_agent_sessions_status_valid"), "agent_sessions", "status IN ('active', 'closed')"
    )