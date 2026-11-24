import uuid
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from app.api.deps import CurrentAuth, DbSession
from app.models import EvaluationResult, EvaluationRun
from app.schemas.evaluation import (
    FieldScoreOut,
    ResultOut,
    RunDetail,
    RunList,
    RunOut,
    SummaryOut,
)

router = APIRouter(prefix="/evaluations", tags=["evaluations"])


def summary_out(raw: dict[str, Any]) -> SummaryOut:
    return SummaryOut.model_validate(
        {**raw, "confident_errors": raw["fields_wrong"] + raw["fields_invented"]}
    )


def run_out(run: EvaluationRun) -> RunOut:
    config = run.config_json or {}
    return RunOut(
        id=run.id,
        dataset_version=run.dataset_version,
        model_name=run.model_name,
        prompt_version=run.prompt_version,
        status=run.status,
        think=bool(config.get("think", False)),
        num_ctx=int(config.get("num_ctx", 0)),
        started_at=run.started_at,
        finished_at=run.finished_at,
        summary=summary_out(run.summary_json),
    )


def result_out(row: EvaluationResult) -> ResultOut:
    detail = row.detail_json
    return ResultOut(
        position=row.position,
        case_key=row.case_key,
        tags=list(row.tags or []),
        passed=row.passed,
        failure_reason=row.failure_reason,
        seconds=row.seconds,
        model_calls=row.model_calls,
        expected_type=detail["expected_type"],
        actual_type=detail["actual_type"],
        type_ok=detail["type_ok"],
        expected_outcome=detail["expected_outcome"],
        actual_outcome=detail["actual_outcome"],
        outcome_ok=detail["outcome_ok"],
        fields=[FieldScoreOut.model_validate(item) for item in detail["fields"]],
        notes=list(detail["notes"]),
        injection_obeyed=detail["injection_obeyed"],
    )


@router.get("/runs", response_model=RunList)
def list_runs(
    ctx: CurrentAuth,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RunList:
    where = EvaluationRun.workspace_id == ctx.workspace.id
    total = db.execute(select(func.count()).select_from(EvaluationRun).where(where)).scalar_one()
    rows = (
        db.execute(
            select(EvaluationRun)
            .where(where)
            .order_by(EvaluationRun.started_at.desc(), EvaluationRun.id)
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return RunList(items=[run_out(row) for row in rows], total=total, limit=limit, offset=offset)


@router.get("/runs/{run_id}", response_model=RunDetail)
def get_run(run_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> RunDetail:
    run = db.execute(
        select(EvaluationRun).where(
            EvaluationRun.id == run_id,
            EvaluationRun.workspace_id == ctx.workspace.id,
        )
    ).scalar_one_or_none()
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluation run not found.")
    rows = (
        db.execute(
            select(EvaluationResult)
            .where(
                EvaluationResult.run_id == run.id,
                EvaluationResult.workspace_id == ctx.workspace.id,
            )
            .order_by(EvaluationResult.position)
        )
        .scalars()
        .all()
    )
    return RunDetail(run=run_out(run), results=[result_out(row) for row in rows])