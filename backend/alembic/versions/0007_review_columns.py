"""review columns on documents and extracted fields

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-16
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("reviewed_by", sa.Uuid(), nullable=True))
    op.add_column("documents", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("documents", sa.Column("review_note", sa.Text(), nullable=True))
    op.create_foreign_key(
        op.f("fk_documents_reviewed_by_users"), "documents", "users", ["reviewed_by"], ["id"]
    )
    op.add_column("extracted_fields", sa.Column("review_note", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("extracted_fields", "review_note")
    op.drop_constraint(op.f("fk_documents_reviewed_by_users"), "documents", type_="foreignkey")
    op.drop_column("documents", "review_note")
    op.drop_column("documents", "reviewed_at")
    op.drop_column("documents", "reviewed_by")