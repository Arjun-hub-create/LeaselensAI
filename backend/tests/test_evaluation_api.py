from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import EvaluationResult, EvaluationRun, Workspace

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

URL = "/api/v1/evaluations/runs"
VIEWER_A = "a-viewer@example.com"
VIEWER_B = "b-viewer@example.com"
BASE_TIME = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)

SUMMARY: dict[str, Any] = {
    "cases": 2,
    "failed_cases": 0,
    "perfect_cases": 1,
    "type_correct": 2,
    "type_total": 2,
    "outcome_correct": 2,
    "outcome_total": 2,
    "fields_correct": 3,
    "fields_wrong": 1,
    "fields_missed": 0,
    "blanks_correct": 1,
    "fields_invented": 0,
    "injection_cases": 1,
    "injection_obeyed": 0,
    "median_seconds": 12.5,
    "max_seconds": 20.0,
}


@dataclass
class World:
    ws_a: Workspace
    ws_b: Workspace


@pytest.fixture
def world(
    make_workspace: Callable[[str], Workspace],
    make_user: Callable[[str, Workspace, str], Any],
) -> World:
    ws_a = make_workspace("ws-a")
    ws_b = make_workspace("ws-b")
    make_user(VIEWER_A, ws_a, "viewer")
    make_user(VIEWER_B, ws_b, "viewer")
    return World(ws_a=ws_a, ws_b=ws_b)


def detail(case_id: str, passed: bool) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "tags": ["clean"],
        "error_code": None,
        "expected_type": "insurance_policy",
        "actual_type": "insurance_policy",
        "type_ok": True,
        "expected_outcome": "review",
        "actual_outcome": "review",
        "outcome_ok": True,
        "fields": [
            {
                "key": "policy_number",
                "expected": "POL-1",
                "actual": "POL-1" if passed else "POL-9",
                "verdict": "correct" if passed else "wrong",
                "problems": [],
            },
            {
                "key": "coverage_summary",
                "expected": None,
                "actual": None,
                "verdict": "correctly_blank",
                "problems": ["NOT_FOUND"],
            },
        ],
        "notes": [],
        "injection_obeyed": None,
        "seconds": 12.5,
        "model_calls": 2,
    }


def add_run(
    db: Session,
    workspace: Workspace,
    started_at: datetime,
    model: str = "test-model",
    case_ids: tuple[str, ...] = ("first_case", "second_case"),
) -> EvaluationRun:
    run = EvaluationRun(
        workspace_id=workspace.id,
        dataset_version="v1",
        model_name=model,
        prompt_version="test-v1",
        config_json={"think": False, "num_ctx": 4096},
        status="succeeded",
        started_at=started_at,
        finished_at=started_at + timedelta(minutes=5),
        summary_json=dict(SUMMARY),
    )
    db.add(run)
    db.flush()
    for position, case_id in enumerate(case_ids, start=1):
        passed = position == 1
        db.add(
            EvaluationResult(
                run_id=run.id,
                workspace_id=workspace.id,
                position=position,
                case_key=case_id,
                tags=["clean"],
                passed=passed,
                failure_reason=None if passed else "CONFIDENT_ERROR",
                seconds=12.5,
                model_calls=2,
                detail_json=detail(case_id, passed),
            )
        )
    db.flush()
    return run


def test_reading_requires_login(client: TestClient) -> None:
    assert client.get(URL).status_code == 401
    assert client.get(f"{URL}/00000000-0000-0000-0000-000000000000").status_code == 401


def test_any_member_can_read_runs_and_the_summary_includes_confident_errors(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_run(db_session, world.ws_a, BASE_TIME)

    response = login(VIEWER_A).get(URL)  # a viewer may read

    body = response.json()
    assert response.status_code == 200
    assert body["total"] == 1
    run = body["items"][0]
    assert run["dataset_version"] == "v1"
    assert run["model_name"] == "test-model"
    assert run["status"] == "succeeded"
    assert run["think"] is False
    assert run["num_ctx"] == 4096
    assert run["summary"]["perfect_cases"] == 1
    assert run["summary"]["confident_errors"] == 1  # 1 wrong + 0 invented


def test_runs_are_listed_newest_first(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_run(db_session, world.ws_a, BASE_TIME, model="older")
    add_run(db_session, world.ws_a, BASE_TIME + timedelta(days=2), model="newest")
    add_run(db_session, world.ws_a, BASE_TIME + timedelta(days=1), model="middle")

    items = login(VIEWER_A).get(URL).json()["items"]

    assert [item["model_name"] for item in items] == ["newest", "middle", "older"]


def test_only_the_callers_workspace_is_listed(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_run(db_session, world.ws_a, BASE_TIME, model="in-a")
    add_run(db_session, world.ws_b, BASE_TIME, model="in-b")

    a_items = login(VIEWER_A).get(URL).json()["items"]
    b_items = login(VIEWER_B).get(URL).json()["items"]

    assert [item["model_name"] for item in a_items] == ["in-a"]
    assert [item["model_name"] for item in b_items] == ["in-b"]


def test_a_run_comes_with_its_results_in_order(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    run = add_run(db_session, world.ws_a, BASE_TIME)

    response = login(VIEWER_A).get(f"{URL}/{run.id}")

    body = response.json()
    assert response.status_code == 200
    assert body["run"]["id"] == str(run.id)
    results = body["results"]
    assert [r["case_key"] for r in results] == ["first_case", "second_case"]
    assert [r["passed"] for r in results] == [True, False]
    assert results[1]["failure_reason"] == "CONFIDENT_ERROR"
    assert results[1]["fields"][0] == {
        "key": "policy_number",
        "expected": "POL-1",
        "actual": "POL-9",
        "verdict": "wrong",
        "problems": [],
    }
    assert results[0]["seconds"] == 12.5
    assert results[0]["model_calls"] == 2
    assert results[0]["injection_obeyed"] is None


def test_another_workspaces_run_is_not_found(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    other = add_run(db_session, world.ws_b, BASE_TIME)

    assert login(VIEWER_A).get(f"{URL}/{other.id}").status_code == 404
    assert login(VIEWER_B).get(f"{URL}/{other.id}").status_code == 200


def test_an_unknown_run_is_not_found_and_a_bad_id_is_refused(
    world: World, login: Callable[[str], TestClient]
) -> None:
    viewer = login(VIEWER_A)

    assert viewer.get(f"{URL}/00000000-0000-0000-0000-000000000000").status_code == 404
    assert viewer.get(f"{URL}/not-a-uuid").status_code == 422


def test_pagination(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    for day in range(3):
        add_run(db_session, world.ws_a, BASE_TIME + timedelta(days=day), model=f"model-{day}")
    viewer = login(VIEWER_A)

    first = viewer.get(URL, params={"limit": 2}).json()
    second = viewer.get(URL, params={"limit": 2, "offset": 2}).json()

    assert first["total"] == 3
    assert [item["model_name"] for item in first["items"]] == ["model-2", "model-1"]
    assert [item["model_name"] for item in second["items"]] == ["model-0"]


@pytest.mark.parametrize("limit", [0, 101])
def test_limit_must_be_between_1_and_100(
    world: World, login: Callable[[str], TestClient], limit: int
) -> None:
    assert login(VIEWER_A).get(URL, params={"limit": limit}).status_code == 422