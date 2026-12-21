from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from app.api.deps import AuthContext, DbSession, require_roles
from app.models import AuditLog, User
from app.schemas.audit import AuditEventOut, AuditList

router = APIRouter(prefix="/audit-logs", tags=["audit"])

AuditAuth = Annotated[AuthContext, Depends(require_roles("admin", "reviewer"))]
OutcomeFilter = Literal["all", "ok", "denied", "failed"]


def escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("", response_model=AuditList)
def list_audit_events(
    ctx: AuditAuth,
    db: DbSession,
    outcome: Annotated[OutcomeFilter, Query()] = "all",
    action: Annotated[
        str | None,
        Query(max_length=120, description="An action name or the start of one."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditList:
    conditions = [AuditLog.workspace_id == ctx.workspace.id]
    if outcome != "all":
        conditions.append(AuditLog.outcome == outcome)
    if action:
        conditions.append(AuditLog.action.like(f"{escape_like(action)}%", escape="\\"))

    total = db.execute(
        select(func.count()).select_from(AuditLog).where(*conditions)
    ).scalar_one()
    rows = (
        db.execute(
            select(AuditLog, User.display_name)
            .outerjoin(User, User.id == AuditLog.actor_user_id)
            .where(*conditions)
            .order_by(AuditLog.created_at.desc(), AuditLog.id)
            .limit(limit)
            .offset(offset)
        )
        .all()
    )
    return AuditList(
        items=[
            AuditEventOut(
                id=row.id,
                created_at=row.created_at,
                actor_name=name,
                actor_role=row.actor_role,
                action=row.action,
                resource_type=row.resource_type,
                resource_id=row.resource_id,
                outcome=row.outcome,
                status_code=row.status_code,
                details=row.details_json,
            )
            for row, name in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
