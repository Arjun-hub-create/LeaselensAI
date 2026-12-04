"""approval requests (things a person must approve)

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "approval_requests",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("target_type", sa.String(length=40), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("action_type", sa.String(length=40), nullable=False),
        sa.Column("proposed_payload_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("decision_by", sa.Uuid(), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("decision_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("workflow_run_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired', 'cancelled')",
            name=op.f("ck_approval_requests_status_valid"),
        ),
        sa.CheckConstraint(
            "(status = 'pending' AND decision_by IS NULL AND decision_at IS NULL) "
            "OR (status IN ('approved', 'rejected') AND decision_by IS NOT NULL AND decision_at IS NOT NULL) "
            "OR status IN ('expired', 'cancelled')",
            name=op.f("ck_approval_requests_decision_matches_status"),
        ),
        sa.CheckConstraint(
            "status <> 'rejected' OR decision_note IS NOT NULL",
            name=op.f("ck_approval_requests_rejection_has_note"),
        ),
        sa.ForeignKeyConstraint(
            ["workflow_run_id", "workspace_id"],
            ["workflow_runs.id", "workflow_runs.workspace_id"],
            name=op.f("fk_approval_requests_workflow_run_id_workflow_runs"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_approval_requests_workspace_id_workspaces"),
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"], ["users.id"], name=op.f("fk_approval_requests_requested_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["decision_by"], ["users.id"], name=op.f("fk_approval_requests_decision_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approval_requests")),
    )
    op.create_index(
        op.f("ix_approval_requests_workspace_id_status_created_at"),
        "approval_requests",
        ["workspace_id", "status", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("uq_approval_requests_one_pending_per_target"),
        "approval_requests",
        ["workspace_id", "action_type", "target_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index(
        op.f("uq_approval_requests_one_pending_per_target"),
        table_name="approval_requests",
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.drop_index(
        op.f("ix_approval_requests_workspace_id_status_created_at"), table_name="approval_requests"
    )
    op.drop_table("approval_requests")