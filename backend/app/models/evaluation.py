"""Evaluation runs. They are made from FICTIONAL fixtures only: no document text is stored."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id"),
        # The same run cannot be saved twice in a workspace.
        UniqueConstraint(
            "workspace_id",
            "dataset_version",
            "model_name",
            "started_at",
            name="uq_evaluation_runs_run_identity",
        ),
        CheckConstraint("status IN ('succeeded', 'partial')", name="status_valid"),
        Index("ix_evaluation_runs_workspace_id_started_at", "workspace_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id"))
    dataset_version: Mapped[str] = mapped_column(String(40))
    model_name: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(80))
    config_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(String(20))  # "partial" means some cases could not run
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class EvaluationResult(Base):
    __tablename__ = "evaluation_results"
    __table_args__ = (
        # A result must belong to a run in the same workspace.
        ForeignKeyConstraint(
            ["run_id", "workspace_id"],
            ["evaluation_runs.id", "evaluation_runs.workspace_id"],
        ),
        UniqueConstraint("run_id", "case_key"),
        UniqueConstraint("run_id", "position"),
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("model_calls >= 0", name="model_calls_nonnegative"),
        CheckConstraint("seconds >= 0", name="seconds_nonnegative"),
        Index("ix_evaluation_results_run_id", "run_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id"))
    position: Mapped[int] = mapped_column(Integer)
    case_key: Mapped[str] = mapped_column(String(100))
    tags: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    passed: Mapped[bool] = mapped_column(Boolean)
    failure_reason: Mapped[str | None] = mapped_column(String(80))  # a stable code, never text
    seconds: Mapped[float] = mapped_column(Float)
    model_calls: Mapped[int] = mapped_column(Integer)
    detail_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )