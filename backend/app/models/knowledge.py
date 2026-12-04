import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class KnowledgeQuery(Base):
    """A trace of one question put to the assistant. The question text is kept only if switched on."""

    __tablename__ = "knowledge_queries"
    __table_args__ = (
        # A NULL property_id is allowed. When there is one, it must be in the same workspace.
        ForeignKeyConstraint(
            ["property_id", "workspace_id"],
            ["properties.id", "properties.workspace_id"],
        ),
        CheckConstraint(
            "status IN ('answered', 'insufficient_evidence', 'failed')", name="status_valid"
        ),
        CheckConstraint("question_hash ~ '^[0-9a-f]{64}$'", name="question_hash_format"),
        CheckConstraint("top_k >= 1 AND top_k <= 50", name="top_k_range"),
        CheckConstraint("latency_ms >= 0", name="latency_nonnegative"),
        CheckConstraint("status <> 'answered' OR answer_text IS NOT NULL", name="answered_has_answer"),
        CheckConstraint("status <> 'failed' OR error_code IS NOT NULL", name="failed_has_error_code"),
        Index("ix_knowledge_queries_workspace_id_created_at", "workspace_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    property_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    question_hash: Mapped[str] = mapped_column(Text)
    question_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24))
    answer_text: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(String(80))  # a stable code, never text
    notes: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    retrieved_chunk_ids: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    cited_chunk_ids: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    top_score: Mapped[float | None] = mapped_column(Float)  # saved so a cut-off can be calibrated later
    chat_model: Mapped[str] = mapped_column(String(100))
    embed_model: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(80))
    top_k: Mapped[int] = mapped_column(Integer)
    latency_ms: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )