"""knowledge queries (saved assistant question traces)

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "knowledge_queries",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), nullable=True),
        sa.Column("question_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column(
            "notes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "retrieved_chunk_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "cited_chunk_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("top_score", sa.Float(), nullable=True),
        sa.Column("chat_model", sa.String(length=100), nullable=False),
        sa.Column("embed_model", sa.String(length=100), nullable=False),
        sa.Column("prompt_version", sa.String(length=80), nullable=False),
        sa.Column("top_k", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('answered', 'insufficient_evidence', 'failed')",
            name=op.f("ck_knowledge_queries_status_valid"),
        ),
        sa.CheckConstraint(
            "question_hash ~ '^[0-9a-f]{64}$'", name=op.f("ck_knowledge_queries_question_hash_format")
        ),
        sa.CheckConstraint(
            "top_k >= 1 AND top_k <= 50", name=op.f("ck_knowledge_queries_top_k_range")
        ),
        sa.CheckConstraint(
            "latency_ms >= 0", name=op.f("ck_knowledge_queries_latency_nonnegative")
        ),
        sa.CheckConstraint(
            "status <> 'answered' OR answer_text IS NOT NULL",
            name=op.f("ck_knowledge_queries_answered_has_answer"),
        ),
        sa.CheckConstraint(
            "status <> 'failed' OR error_code IS NOT NULL",
            name=op.f("ck_knowledge_queries_failed_has_error_code"),
        ),
        sa.ForeignKeyConstraint(
            ["property_id", "workspace_id"],
            ["properties.id", "properties.workspace_id"],
            name=op.f("fk_knowledge_queries_property_id_properties"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"],
            name=op.f("fk_knowledge_queries_workspace_id_workspaces"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_knowledge_queries_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_queries")),
    )
    op.create_index(
        op.f("ix_knowledge_queries_workspace_id_created_at"),
        "knowledge_queries",
        ["workspace_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_knowledge_queries_workspace_id_created_at"), table_name="knowledge_queries")
    op.drop_table("knowledge_queries")