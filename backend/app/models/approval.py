import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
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


class ApprovalRequest(Base):
    """Something a person must approve before anything happens. Approving never sends anything."""

    __tablename__ = "approval_requests"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id"),
        # A NULL workflow_run_id is allowed. When there is one, it must be in the same workspace.
        ForeignKeyConstraint(
            ["workflow_run_id", "workspace_id"],
            ["workflow_runs.id", "workflow_runs.workspace_id"],
        ),
        UniqueConstraint(
            "workspace_id",
            "action_type",
            "target_id",
            name="uq_approval_requests_one_pending_per_target"
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired', 'cancelled')",
            name="status_valid",
        ),
        CheckConstraint(
            "(status = 'pending' AND decision_by IS NULL AND decision_at IS NULL) "
            "OR (status IN ('approved', 'rejected') AND decision_by IS NOT NULL AND decision_at IS NOT NULL) "
            "OR status IN ('expired', 'cancelled')",
            name="decision_matches_status",
        ),
        CheckConstraint("status <> 'rejected' OR decision_note IS NOT NULL", name="rejection_has_note"),
        Index(
            "ix_approval_requests_workspace_id_status_created_at",
            "workspace_id",
            "status",
            "created_at",
        ),
        # At most one pending request for the same thing (for example, one pending reminder per property).
        Index(
            "uq_approval_requests_one_pending_per_target",
            "workspace_id",
            "action_type",
            "target_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id"))
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    target_type: Mapped[str] = mapped_column(String(40))
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    action_type: Mapped[str] = mapped_column(String(40))
    proposed_payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20))
    decision_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decision_note: Mapped[str | None] = mapped_column(Text)
    decision_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    workflow_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )