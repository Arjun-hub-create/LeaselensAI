"""A small engine for fixed, inspectable workflows. Plain code: steps are written in Python.

A workflow is an ordered list of steps. Every run and every step is recorded with its status and
times, and with SAFE summaries only: counts and settings, never document text and never exception
text. If a step fails, the later steps are recorded as skipped and the run is marked failed. The run
row is committed BEFORE the first step, so a failure is always visible.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.models import WorkflowRun, WorkflowStepRun

logger = logging.getLogger("leaselens.workflows")

# Fixed messages. Text from exceptions is never stored, because it can contain file content.
ERROR_SUMMARIES = {
    "BAD_PARAMS": "The workflow settings were not usable.",
    "UNEXPECTED": "The workflow step stopped with an unexpected error.",
}
DEFAULT_ERROR_SUMMARY = "The workflow step failed."


def error_summary(code: str) -> str:
    return ERROR_SUMMARIES.get(code, DEFAULT_ERROR_SUMMARY)


class StepError(Exception):
    """A step failed in a way worth reporting. `code` is a stable machine-readable code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class WorkflowParams(BaseModel):
    """What every workflow accepts. Each workflow adds its own settings."""

    model_config = ConfigDict(extra="forbid")

    property_id: UUID | None = None


@dataclass
class StepContext:
    db: Session
    workspace_id: UUID
    user_id: UUID  # who started the run
    run_id: UUID
    params: WorkflowParams
    today: date
    state: dict[str, Any] = field(default_factory=dict)  # shared between steps, never stored as is


@dataclass(frozen=True)
class StepOutput:
    input_summary: dict[str, Any]
    output_summary: dict[str, Any]


@dataclass(frozen=True)
class Step:
    key: str
    name: str
    run: Callable[[StepContext], StepOutput]


@dataclass(frozen=True)
class WorkflowDefinition:
    code: str
    name: str
    version: int
    description: str
    enabled: bool
    params_model: type[WorkflowParams]
    steps: tuple[Step, ...]  # the last step puts the run's result in ctx.state["result"]


def _record_step(
    db: Session,
    run_id: UUID,
    workspace_id: UUID,
    order: int,
    step: Step,
    status: str,
    started: datetime,
    input_summary: dict[str, Any],
    output_summary: dict[str, Any],
    code: str | None,
) -> None:
    db.add(
        WorkflowStepRun(
            run_id=run_id,
            workspace_id=workspace_id,
            step_key=step.key,
            step_name=step.name,
            step_order=order,
            status=status,
            input_summary_json=input_summary,
            output_summary_json=output_summary,
            error_code=code,
            error_summary=error_summary(code) if code is not None else None,
            started_at=started,
            finished_at=datetime.now(UTC),
        )
    )


def run_workflow(
    db: Session,
    definition: WorkflowDefinition,
    *,
    workspace_id: UUID,
    user_id: UUID,
    params: WorkflowParams,
    today: date,
) -> WorkflowRun:
    """Run every step in order and return the finished run. Commits as it goes."""
    run = WorkflowRun(
        workspace_id=workspace_id,
        workflow_code=definition.code,
        workflow_version=definition.version,
        property_id=params.property_id,
        triggered_by=user_id,
        status="running",
        input_summary_json=params.model_dump(mode="json"),
        started_at=datetime.now(UTC),
    )
    db.add(run)
    db.commit()  # visible from now on, even if a step fails
    run_id = run.id

    ctx = StepContext(
        db=db,
        workspace_id=workspace_id,
        user_id=user_id,
        run_id=run_id,
        params=params,
        today=today,
    )
    failure: str | None = None

    for order, step in enumerate(definition.steps, start=1):
        started = datetime.now(UTC)
        if failure is not None:
            _record_step(db, run_id, workspace_id, order, step, "skipped", started, {}, {}, None)
            db.commit()
            continue
        try:
            output = step.run(ctx)
        except StepError as error:
            db.rollback()
            failure = error.code
            _record_step(db, run_id, workspace_id, order, step, "failed", started, {}, {}, failure)
        except Exception as error:  # noqa: BLE001 - one bad step must never lose the run's record
            db.rollback()
            # Only the exception's type is logged. Its message and traceback can contain file text.
            logger.error("workflow %s step %s hit an unexpected %s", run_id, step.key, type(error).__name__)
            failure = "UNEXPECTED"
            _record_step(db, run_id, workspace_id, order, step, "failed", started, {}, {}, failure)
        else:
            _record_step(
                db,
                run_id,
                workspace_id,
                order,
                step,
                "succeeded",
                started,
                output.input_summary,
                output.output_summary,
                None,
            )
        db.commit()

    finished = db.get(WorkflowRun, run_id)  # fresh, in case a rollback expired the object
    if finished is None:
        raise RuntimeError("The workflow run disappeared.")
    finished.status = "failed" if failure is not None else "succeeded"
    finished.error_code = failure
    finished.finished_at = datetime.now(UTC)
    finished.output_summary_json = {} if failure is not None else dict(ctx.state.get("result", {}))
    db.commit()
    db.refresh(finished)
    return finished