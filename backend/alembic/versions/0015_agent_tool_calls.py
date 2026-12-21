"""agent sessions and tool call records

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Lets a tool call be checked as belonging to the same workspace as its approval request.
    op.create_unique_constraint(
        op.f("uq_approval_requests_id_workspace_id"),
        "approval_requests",
        ["id", "workspace_id"],
    )

    op.create_table(
        "agent_sessions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('active', 'closed')", name=op.f("ck_agent_sessions_status_valid")),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f("fk_agent_sessions_workspace_id_workspaces")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_agent_sessions_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_sessions")),
        sa.UniqueConstraint("id", "workspace_id", name=op.f("uq_agent_sessions_id_workspace_id")),
    )
    op.create_index(
        op.f("ix_agent_sessions_workspace_id_user_id_created_at"),
        "agent_sessions",
        ["workspace_id", "user_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "agent_tool_calls",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("tool_name", sa.String(length=60), nullable=False),
        sa.Column(
            "arguments_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "result_summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("approval_request_id", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('ok', 'denied', 'invalid', 'error')",
            name=op.f("ck_agent_tool_calls_status_valid"),
        ),
        sa.CheckConstraint(
            "status = 'ok' OR error_code IS NOT NULL",
            name=op.f("ck_agent_tool_calls_failure_has_error_code"),
        ),
        sa.CheckConstraint(
            "finished_at >= started_at", name=op.f("ck_agent_tool_calls_finished_after_started")
        ),
        sa.ForeignKeyConstraint(
            ["session_id", "workspace_id"],
            ["agent_sessions.id", "agent_sessions.workspace_id"],
            name=op.f("fk_agent_tool_calls_session_id_agent_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["approval_request_id", "workspace_id"],
            ["approval_requests.id", "approval_requests.workspace_id"],
            name=op.f("fk_agent_tool_calls_approval_request_id_approval_requests"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f("fk_agent_tool_calls_workspace_id_workspaces")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_tool_calls")),
    )
    op.create_index(
        op.f("ix_agent_tool_calls_session_id_started_at"),
        "agent_tool_calls",
        ["session_id", "started_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_agent_tool_calls_session_id_started_at"), table_name="agent_tool_calls")
    op.drop_table("agent_tool_calls")
    op.drop_index(op.f("ix_agent_sessions_workspace_id_user_id_created_at"), table_name="agent_sessions")
    op.drop_table("agent_sessions")
    op.drop_constraint(
        op.f("uq_approval_requests_id_workspace_id"), "approval_requests", type_="unique"
    )