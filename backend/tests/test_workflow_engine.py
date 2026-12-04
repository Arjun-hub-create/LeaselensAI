from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Property, User, WorkflowRun, WorkflowStepRun, Workspace
from app.workflows.engine import (
    ERROR_SUMMARIES,
    Step,
    StepContext,
    StepError,
    StepOutput,
    WorkflowDefinition,
    WorkflowParams,
    run_workflow,
)

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

TODAY = date(2026, 11, 16)


def first_step(ctx: StepContext) -> StepOutput:
    ctx.state["seen"] = True
    return StepOutput({"in": 1}, {"out": 2})


def last_step(ctx: StepContext) -> StepOutput:
    ctx.state["result"] = {"done": ctx.state.get("seen", False)}
    return StepOutput({}, {"ok": True})


def failing_step(ctx: StepContext) -> StepOutput:
    raise StepError("SOME_CODE")


def exploding_step(ctx: StepContext) -> StepOutput:
    raise RuntimeError("secret internal detail from a document")


def make_definition(*steps: Step) -> WorkflowDefinition:
    return WorkflowDefinition(
        code="test_workflow",
        name="Test workflow",
        version=3,
        description="d",
        enabled=True,
        params_model=WorkflowParams,
        steps=steps,
    )


@dataclass
class World:
    ws: Workspace
    user: User


@pytest.fixture
def world(
    make_workspace: Callable[[str], Workspace],
    make_user: Callable[[str, Workspace, str], User],
) -> World:
    ws = make_workspace("ws-engine")
    return World(ws=ws, user=make_user("engine@example.com", ws, "property_manager"))


def steps_of(db: Session, run: WorkflowRun) -> list[WorkflowStepRun]:
    return list(
        db.execute(
            select(WorkflowStepRun)
            .where(WorkflowStepRun.run_id == run.id)
            .order_by(WorkflowStepRun.step_order)
        ).scalars()
    )


def execute(db: Session, world: World, definition: WorkflowDefinition, params: WorkflowParams | None = None) -> WorkflowRun:
    return run_workflow(
        db,
        definition,
        workspace_id=world.ws.id,
        user_id=world.user.id,
        params=params or WorkflowParams(),
        today=TODAY,
    )


def test_a_run_records_every_step_with_its_summaries(world: World, db_session: Session) -> None:
    definition = make_definition(Step("first", "First step", first_step), Step("last", "Last step", last_step))

    run = execute(db_session, world, definition)

    assert run.status == "succeeded"
    assert run.error_code is None
    assert run.workflow_code == "test_workflow"
    assert run.workflow_version == 3
    assert run.workspace_id == world.ws.id
    assert run.triggered_by == world.user.id
    assert run.input_summary_json == {"property_id": None}
    assert run.output_summary_json == {"done": True}  # the first step's work reached the last one
    assert run.finished_at is not None
    assert run.finished_at >= run.started_at

    first, last = steps_of(db_session, run)
    assert (first.step_order, first.step_key, first.step_name) == (1, "first", "First step")
    assert (last.step_order, last.step_key) == (2, "last")
    assert first.status == "succeeded"
    assert first.input_summary_json == {"in": 1}
    assert first.output_summary_json == {"out": 2}
    assert first.error_code is None
    assert first.error_summary is None
    assert first.finished_at >= first.started_at
    assert first.workspace_id == world.ws.id


def test_a_failing_step_fails_the_run_and_skips_what_follows(world: World, db_session: Session) -> None:
    definition = make_definition(
        Step("first", "First", first_step),
        Step("boom", "Failing", failing_step),
        Step("last", "Last", last_step),
    )

    run = execute(db_session, world, definition)

    assert run.status == "failed"
    assert run.error_code == "SOME_CODE"
    assert run.output_summary_json == {}  # a failed run has no result
    first, boom, last = steps_of(db_session, run)
    assert first.status == "succeeded"
    assert boom.status == "failed"
    assert boom.error_code == "SOME_CODE"
    assert boom.error_summary == "The workflow step failed."  # a fixed message for an unknown code
    assert last.status == "skipped"
    assert last.output_summary_json == {}
    assert last.error_code is None


def test_an_unexpected_error_is_recorded_without_its_text(world: World, db_session: Session) -> None:
    definition = make_definition(Step("boom", "Exploding", exploding_step), Step("last", "Last", last_step))

    run = execute(db_session, world, definition)

    assert run.status == "failed"
    assert run.error_code == "UNEXPECTED"
    boom, last = steps_of(db_session, run)
    assert boom.error_summary == ERROR_SUMMARIES["UNEXPECTED"]
    assert "secret" not in (boom.error_summary or "")
    assert "secret" not in str(run.input_summary_json) + str(run.output_summary_json)
    assert last.status == "skipped"


def test_a_failed_run_is_still_saved(world: World, db_session: Session) -> None:
    execute(db_session, world, make_definition(Step("boom", "Failing", failing_step)))

    count = db_session.execute(
        select(func.count()).select_from(WorkflowRun).where(WorkflowRun.workspace_id == world.ws.id)
    ).scalar_one()
    assert count == 1


def test_the_property_a_run_was_for_is_recorded(world: World, db_session: Session) -> None:
    prop = Property(
        workspace_id=world.ws.id,
        property_code="P-1",
        name="Sample",
        property_type="residential",
        city="Pune",
        country_code="IN",
    )
    db_session.add(prop)
    db_session.flush()

    run = execute(
        db_session,
        world,
        make_definition(Step("last", "Last", last_step)),
        WorkflowParams(property_id=prop.id),
    )

    assert run.property_id == prop.id
    assert run.input_summary_json == {"property_id": str(prop.id)}


def test_a_workflow_with_no_steps_succeeds_with_an_empty_result(world: World, db_session: Session) -> None:
    run = execute(db_session, world, make_definition())

    assert run.status == "succeeded"
    assert run.output_summary_json == {}
    assert steps_of(db_session, run) == []


def test_workflow_settings_cannot_carry_unknown_fields() -> None:
    with pytest.raises(ValueError):
        WorkflowParams.model_validate({"workspace_id": "x"})