"""allow malformed question hashes to reach the format constraint

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-25
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "knowledge_queries",
        "question_hash",
        existing_type=sa.CHAR(length=64),
        type_=sa.Text(),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "knowledge_queries",
        "question_hash",
        existing_type=sa.Text(),
        type_=sa.CHAR(length=64),
        existing_nullable=False,
    )
