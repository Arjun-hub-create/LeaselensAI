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


class ExtractionRun(Base):
    """One attempt to extract fields from a document, with the model and prompt that made it."""

    __tablename__ = "extraction_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "workspace_id"],
            ["documents.id", "documents.workspace_id"],
        ),
        # Lets extracted_fields point at (run, document, workspace) so all three always agree.
        UniqueConstraint("id", "document_id", "workspace_id"),
        CheckConstraint(
            "status IN ('running', 'succeeded', 'needs_review', 'failed')",
            name="status_valid",
        ),
        Index("ix_extraction_runs_document_id_started_at", "document_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id"))
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    model_name: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(24), server_default="running")
    # raw_output stays empty by default: raw model text can contain document content.
    raw_output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Only stable codes such as MODEL_OUTPUT_INVALID are stored here, never document text.
    validation_errors: Mapped[list[str] | None] = mapped_column(JSONB)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExtractedField(Base):
    """A proposed value. It becomes trusted only after a person approves it."""

    __tablename__ = "extracted_fields"
    __table_args__ = (
        ForeignKeyConstraint(
            ["extraction_run_id", "document_id", "workspace_id"],
            ["extraction_runs.id", "extraction_runs.document_id", "extraction_runs.workspace_id"],
        ),
        UniqueConstraint("extraction_run_id", "field_key"),
        CheckConstraint(
            "review_status IN ('pending', 'approved', 'rejected', 'corrected')",
            name="review_status_valid",
        ),
        CheckConstraint(
            "page_number IS NULL OR page_number >= 1", name="page_number_positive"
        ),
        CheckConstraint(
            "review_status = 'pending' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="reviewed_fields_complete",
        ),
        Index("ix_extracted_fields_document_id", "document_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id"))
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    extraction_run_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    field_key: Mapped[str] = mapped_column(String(100))
    value_json: Mapped[dict[str, Any]] = mapped_column(JSONB)  # {"raw": "<text as written>"}
    normalised_value: Mapped[str | None] = mapped_column(Text)
    page_number: Mapped[int | None] = mapped_column(Integer)
    evidence_quote: Mapped[str | None] = mapped_column(Text)
    problems: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    review_status: Mapped[str] = mapped_column(String(20), server_default="pending")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )