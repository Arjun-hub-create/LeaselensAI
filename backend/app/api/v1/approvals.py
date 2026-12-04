import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, CurrentAuth, DbSession, require_roles
from app.models import ApprovalRequest, Property, User
from app.schemas.approval import ApprovalList, ApprovalOut, DecisionRequest
from app.workflows.reminders import ACTION_TYPE, ReminderDraftPayload

router = APIRouter(prefix="/approvals", tags=["approvals"])

# Every role may read. Only these roles may decide. require_roles also checks the CSRF header.
DecideAuth = Annotated[AuthContext, Depends(require_roles("admin", "reviewer"))]

StatusFilter = Literal["pending", "approved", "rejected", "expired", "cancelled", "all"]


def names_for(db: Session, rows: Iterable[ApprovalRequest]) -> dict[uuid.UUID, str]:
    ids = {row.requested_by for row in rows} | {row.decision_by for row in rows if row.decision_by}
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.display_name).where(User.id.in_(ids))).all())


def to_out(row: ApprovalRequest, names: dict[uuid.UUID, str]) -> ApprovalOut:
    return ApprovalOut(
        id=row.id,
        action_type=row.action_type,
        target_type=row.target_type,
        target_id=row.target_id,
        status=row.status,
        requested_by_name=names.get(row.requested_by),
        decision_by_name=names.get(row.decision_by) if row.decision_by else None,
        decision_note=row.decision_note,
        decision_at=row.decision_at,
        created_at=row.created_at,
        workflow_run_id=row.workflow_run_id,
        payload=row.proposed_payload_json,
    )


@router.get("", response_model=ApprovalList)
def list_approvals(
    ctx: CurrentAuth,
    db: DbSession,
    status_filter: Annotated[StatusFilter, Query(alias="status")] = "pending",
    action_type: Annotated[str | None, Query(max_length=40)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ApprovalList:
    conditions = [ApprovalRequest.workspace_id == ctx.workspace.id]
    if status_filter != "all":
        conditions.append(ApprovalRequest.status == status_filter)
    if action_type is not None:
        conditions.append(ApprovalRequest.action_type == action_type)
    total = db.execute(
        select(func.count()).select_from(ApprovalRequest).where(*conditions)
    ).scalar_one()
    rows = list(
        db.execute(
            select(ApprovalRequest)
            .where(*conditions)
            .order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.id)
            .limit(limit)
            .offset(offset)
        ).scalars()
    )
    names = names_for(db, rows)
    return ApprovalList(items=[to_out(row, names) for row in rows], total=total, limit=limit, offset=offset)


@router.get("/{approval_id}", response_model=ApprovalOut)
def get_approval(approval_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> ApprovalOut:
    row = db.execute(
        select(ApprovalRequest).where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.workspace_id == ctx.workspace.id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Approval request not found.")
    return to_out(row, names_for(db, [row]))


@router.post("/{approval_id}/decision", response_model=ApprovalOut)
def decide(
    approval_id: uuid.UUID, body: DecisionRequest, ctx: DecideAuth, db: DbSession
) -> ApprovalOut:
    row = db.execute(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.workspace_id == ctx.workspace.id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Approval request not found.")
    if row.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "This request has already been decided.")

    if body.decision == "approve":
        # Re-check everything now: the world may have changed since the draft was written.
        if row.action_type != ACTION_TYPE:
            raise HTTPException(status.HTTP_409_CONFLICT, "This kind of request cannot be approved yet.")
        try:
            ReminderDraftPayload.model_validate(row.proposed_payload_json)
        except ValidationError:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "The draft is damaged and cannot be approved. Reject it instead."
            ) from None
        prop = db.execute(
            select(Property.status).where(
                Property.id == row.target_id,
                Property.workspace_id == ctx.workspace.id,
            )
        ).first()
        if prop is None or prop.status != "active":
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "The property is no longer active, so this draft cannot be approved. Reject it instead.",
            )

    row.status = "approved" if body.decision == "approve" else "rejected"
    row.decision_by = ctx.user.id
    row.decision_at = datetime.now(UTC)
    row.decision_note = body.note
    db.commit()
    db.refresh(row)
    return to_out(row, names_for(db, [row]))