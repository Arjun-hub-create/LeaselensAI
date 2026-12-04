"""workflow runs and step runs

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "workflow_runs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("workflow_code", sa.String(length=60), nullable=False),
        sa.Column("workflow_version", sa.Integer(), nullable=False),
        sa.Column("property_id", sa.Uuid(), nullable=True),
        sa.Column("triggered_by", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column(
            "input_summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "output_summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'failed')", name=op.f("ck_workflow_runs_status_valid")
        ),
        sa.CheckConstraint(
            "status <> 'failed' OR error_code IS NOT NULL",
            name=op.f("ck_workflow_runs_failed_has_error_code"),
        ),
        sa.CheckConstraint("workflow_version >= 1", name=op.f("ck_workflow_runs_version_positive")),
        sa.CheckConstraint(
            "finished_at IS NULL OR finished_at >= started_at",
            name=op.f("ck_workflow_runs_finished_after_started"),
        ),
        sa.ForeignKeyConstraint(
            ["property_id", "workspace_id"],
            ["properties.id", "properties.workspace_id"],
            name=op.f("fk_workflow_runs_property_id_properties"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f("fk_workflow_runs_workspace_id_workspaces")
        ),
        sa.ForeignKeyConstraint(
            ["triggered_by"], ["users.id"], name=op.f("fk_workflow_runs_triggered_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_runs")),
        sa.UniqueConstraint("id", "workspace_id", name=op.f("uq_workflow_runs_id_workspace_id")),
    )
    op.create_index(
        op.f("ix_workflow_runs_workspace_id_started_at"),
        "workflow_runs",
        ["workspace_id", "started_at"],
        unique=False,
    )

    op.create_table(
        "workflow_step_runs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("step_key", sa.String(length=60), nullable=False),
        sa.Column("step_name", sa.String(length=160), nullable=False),
        sa.Column("step_order", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "input_summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "output_summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('succeeded', 'failed', 'skipped')",
            name=op.f("ck_workflow_step_runs_status_valid"),
        ),
        sa.CheckConstraint("step_order >= 1", name=op.f("ck_workflow_step_runs_step_order_positive")),
        sa.CheckConstraint(
            "finished_at >= started_at", name=op.f("ck_workflow_step_runs_finished_after_started")
        ),
        sa.ForeignKeyConstraint(
            ["run_id", "workspace_id"],
            ["workflow_runs.id", "workflow_runs.workspace_id"],
            name=op.f("fk_workflow_step_runs_run_id_workflow_runs"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_workflow_step_runs_workspace_id_workspaces"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_step_runs")),
        sa.UniqueConstraint(
            "run_id", "step_order", name=op.f("uq_workflow_step_runs_run_id_step_order")
        ),
        sa.UniqueConstraint("run_id", "step_key", name=op.f("uq_workflow_step_runs_run_id_step_key")),
    )
    op.create_index(
        op.f("ix_workflow_step_runs_run_id"), "workflow_step_runs", ["run_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_workflow_step_runs_run_id"), table_name="workflow_step_runs")
    op.drop_table("workflow_step_runs")
    op.drop_index(op.f("ix_workflow_runs_workspace_id_started_at"), table_name="workflow_runs")
    op.drop_table("workflow_runs")