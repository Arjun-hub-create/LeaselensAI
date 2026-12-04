import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, CurrentAuth, DbSession, require_roles
from app.models import Property, User, WorkflowRun, WorkflowStepRun
from app.schemas.workflow import (
    RunDetail,
    RunList,
    RunSummaryOut,
    StartRunRequest,
    StepOut,
    WorkflowOut,
)
from app.workflows.engine import error_summary, run_workflow
from app.workflows.registry import WORKFLOWS

router = APIRouter(tags=["workflows"])

# Every role may read runs. These roles may start one. require_roles also checks the CSRF header.
RunAuth = Annotated[
    AuthContext, Depends(require_roles("admin", "property_manager", "reviewer"))
]


def today() -> date:
    """The server's local date. Tests replace this so results do not depend on the real date."""
    return date.today()


def _duration_ms(start, end) -> int | None:  # type: ignore[no-untyped-def]
    if end is None:
        return None
    return max(0, int((end - start).total_seconds() * 1000))


def to_summary(run: WorkflowRun, triggered_by_name: str | None) -> RunSummaryOut:
    definition = WORKFLOWS.get(run.workflow_code)
    return RunSummaryOut(
        id=run.id,
        workflow_code=run.workflow_code,
        workflow_name=definition.name if definition else run.workflow_code,
        workflow_version=run.workflow_version,
        status=run.status,
        property_id=run.property_id,
        triggered_by_name=triggered_by_name,
        started_at=run.started_at,
        finished_at=run.finished_at,
        duration_ms=_duration_ms(run.started_at, run.finished_at),
        error_code=run.error_code,
        error_summary=error_summary(run.error_code) if run.error_code else None,
        input_summary=run.input_summary_json,
    )


def to_detail(run: WorkflowRun, triggered_by_name: str | None, steps: list[WorkflowStepRun]) -> RunDetail:
    summary = to_summary(run, triggered_by_name)
    return RunDetail(
        **summary.model_dump(),
        output_summary=run.output_summary_json,
        steps=[
            StepOut(
                step_key=step.step_key,
                step_name=step.step_name,
                step_order=step.step_order,
                status=step.status,
                input_summary=step.input_summary_json,
                output_summary=step.output_summary_json,
                error_code=step.error_code,
                error_summary=step.error_summary,
                started_at=step.started_at,
                finished_at=step.finished_at,
                duration_ms=_duration_ms(step.started_at, step.finished_at) or 0,
            )
            for step in steps
        ],
    )


def load_steps(db: Session, run: WorkflowRun) -> list[WorkflowStepRun]:
    return list(
        db.execute(
            select(WorkflowStepRun)
            .where(
                WorkflowStepRun.run_id == run.id,
                WorkflowStepRun.workspace_id == run.workspace_id,
            )
            .order_by(WorkflowStepRun.step_order)
        ).scalars()
    )


@router.get("/workflows", response_model=list[WorkflowOut])
def list_workflows(_ctx: CurrentAuth) -> list[WorkflowOut]:
    return [
        WorkflowOut(
            code=definition.code,
            name=definition.name,
            version=definition.version,
            description=definition.description,
            enabled=definition.enabled,
        )
        for definition in WORKFLOWS.values()
    ]


@router.post(
    "/workflows/{code}/runs", response_model=RunDetail, status_code=status.HTTP_201_CREATED
)
def start_run(code: str, body: StartRunRequest, ctx: RunAuth, db: DbSession) -> RunDetail:
    definition = WORKFLOWS.get(code)
    if definition is None or not definition.enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workflow not found.")
    try:
        params = definition.params_model.model_validate(body.params)
    except ValidationError:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The workflow settings are not valid."
        ) from None

    if params.property_id is not None:
        owned = db.execute(
            select(Property.id).where(
                Property.id == params.property_id,
                Property.workspace_id == ctx.workspace.id,
            )
        ).first()
        if owned is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Property not found.")

    run = run_workflow(
        db,
        definition,
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
        params=params,
        today=today(),
    )
    return to_detail(run, ctx.user.display_name, load_steps(db, run))


@router.get("/workflow-runs", response_model=RunList)
def list_runs(
    ctx: CurrentAuth,
    db: DbSession,
    code: Annotated[str | None, Query(max_length=60)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RunList:
    conditions = [WorkflowRun.workspace_id == ctx.workspace.id]
    if code is not None:
        conditions.append(WorkflowRun.workflow_code == code)
    total = db.execute(select(func.count()).select_from(WorkflowRun).where(*conditions)).scalar_one()
    rows = db.execute(
        select(WorkflowRun, User.display_name)
        .outerjoin(User, User.id == WorkflowRun.triggered_by)
        .where(*conditions)
        .order_by(WorkflowRun.started_at.desc(), WorkflowRun.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return RunList(
        items=[to_summary(run, name) for run, name in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/workflow-runs/{run_id}", response_model=RunDetail)
def get_run(run_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> RunDetail:
    row = db.execute(
        select(WorkflowRun, User.display_name)
        .outerjoin(User, User.id == WorkflowRun.triggered_by)
        .where(WorkflowRun.id == run_id, WorkflowRun.workspace_id == ctx.workspace.id)
    ).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workflow run not found.")
    run, name = row
    return to_detail(run, name, load_steps(db, run))