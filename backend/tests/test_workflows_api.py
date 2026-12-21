import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Property, PropertyLedgerEntry, User, WorkflowRun, Workspace

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

TODAY = date(2026, 11, 16)
ADMIN_A = "a-admin@example.com"
MANAGER_A = "a-manager@example.com"
REVIEWER_A = "a-reviewer@example.com"
VIEWER_A = "a-viewer@example.com"
MANAGER_B = "b-manager@example.com"
START = "/api/v1/workflows/expiry_review/runs"
RUNS = "/api/v1/workflow-runs"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.api.v1.workflows.today", lambda: TODAY)


@dataclass
class World:
    ws_a: Workspace
    ws_b: Workspace
    manager_a: User
    prop_a: Property
    prop_b: Property


def add_property(db: Session, workspace: Workspace, code: str) -> Property:
    prop = Property(
        workspace_id=workspace.id,
        property_code=code,
        name=f"Property {code}",
        property_type="residential",
        city="Pune",
        country_code="IN",
    )
    db.add(prop)
    db.flush()
    return prop


@pytest.fixture
def world(
    make_workspace: Callable[[str], Workspace],
    make_user: Callable[[str, Workspace, str], User],
    db_session: Session,
) -> World:
    ws_a = make_workspace("ws-a")
    ws_b = make_workspace("ws-b")
    make_user(ADMIN_A, ws_a, "admin")
    manager_a = make_user(MANAGER_A, ws_a, "property_manager")
    make_user(REVIEWER_A, ws_a, "reviewer")
    make_user(VIEWER_A, ws_a, "viewer")
    make_user(MANAGER_B, ws_b, "property_manager")
    return World(
        ws_a=ws_a,
        ws_b=ws_b,
        manager_a=manager_a,
        prop_a=add_property(db_session, ws_a, "P-1"),
        prop_b=add_property(db_session, ws_b, "P-9"),
    )


def csrf(test_client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": test_client.cookies.get(settings.csrf_cookie_name) or ""}


def start(test_client: TestClient, params: dict[str, Any] | None = None, code: str = "expiry_review") -> Response:
    body: dict[str, Any] = {} if params is None else {"params": params}
    return test_client.post(f"/api/v1/workflows/{code}/runs", json=body, headers=csrf(test_client))


def count_runs(db: Session, workspace: Workspace) -> int:
    return db.execute(
        select(func.count()).select_from(WorkflowRun).where(WorkflowRun.workspace_id == workspace.id)
    ).scalar_one()


def test_everything_requires_login(client: TestClient) -> None:
    assert client.get("/api/v1/workflows").status_code == 401
    assert client.post(START, json={}).status_code == 401
    assert client.get(RUNS).status_code == 401
    assert client.get(f"{RUNS}/{uuid.uuid4()}").status_code == 401


@pytest.mark.parametrize("email", [ADMIN_A, MANAGER_A, REVIEWER_A, VIEWER_A])
def test_every_role_can_list_the_workflows(
    world: World, login: Callable[[str], TestClient], email: str
) -> None:
    response = login(email).get("/api/v1/workflows")

    assert response.status_code == 200
    workflows = {item["code"]: item for item in response.json()}
    assert set(workflows) == {"expiry_review", "reminder_draft"}
    workflow = workflows["expiry_review"]
    assert workflow["name"] == "Upcoming expiry review"
    assert workflow["version"] == 1
    assert workflow["enabled"] is True
    assert "changes nothing" in workflow["description"]


@pytest.mark.parametrize(
    ("email", "allowed"),
    [(ADMIN_A, True), (MANAGER_A, True), (REVIEWER_A, True), (VIEWER_A, False)],
)
def test_only_some_roles_can_start_a_run(
    world: World, login: Callable[[str], TestClient], db_session: Session, email: str, allowed: bool
) -> None:
    response = start(login(email))

    assert response.status_code == (201 if allowed else 403)
    assert count_runs(db_session, world.ws_a) == (1 if allowed else 0)


def test_starting_a_run_needs_the_csrf_header(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    response = login(MANAGER_A).post(START, json={})

    assert response.status_code == 403
    assert count_runs(db_session, world.ws_a) == 0


def test_a_started_run_comes_back_finished_with_its_steps_and_result(
    world: World, login: Callable[[str], TestClient]
) -> None:
    response = start(login(MANAGER_A), {"within_days": 90})

    body = response.json()
    assert response.status_code == 201
    assert body["workflow_code"] == "expiry_review"
    assert body["workflow_name"] == "Upcoming expiry review"
    assert body["status"] == "succeeded"
    assert body["error_code"] is None
    assert body["triggered_by_name"] == world.manager_a.display_name
    assert body["input_summary"] == {"property_id": None, "within_days": 90}
    assert body["finished_at"] is not None
    assert body["duration_ms"] >= 0
    assert [s["step_key"] for s in body["steps"]] == ["find", "group", "prepare"]
    assert all(s["status"] == "succeeded" for s in body["steps"])
    assert body["output_summary"]["within_days"] == 90
    assert body["output_summary"]["total"] == 0
    assert body["output_summary"]["as_of"] == "2026-11-16"


def test_the_default_window_is_60_days(world: World, login: Callable[[str], TestClient]) -> None:
    body = start(login(MANAGER_A)).json()

    assert body["input_summary"]["within_days"] == 60


def test_a_run_can_be_limited_to_one_property(
    world: World, login: Callable[[str], TestClient]
) -> None:
    body = start(login(MANAGER_A), {"property_id": str(world.prop_a.id)}).json()

    assert body["property_id"] == str(world.prop_a.id)


def test_an_unknown_workflow_is_not_found(world: World, login: Callable[[str], TestClient]) -> None:
    assert start(login(MANAGER_A), code="no_such_workflow").status_code == 404


@pytest.mark.parametrize(
    "params",
    [
        {"within_days": 0},
        {"within_days": 366},
        {"within_days": "soon"},
        {"property_id": "not-a-uuid"},
        {"workspace_id": str(uuid.uuid4())},
        {"unknown": 1},
    ],
)
def test_bad_settings_are_refused_and_no_run_is_created(
    world: World, login: Callable[[str], TestClient], db_session: Session, params: dict[str, Any]
) -> None:
    response = start(login(MANAGER_A), params)

    assert response.status_code == 422
    assert count_runs(db_session, world.ws_a) == 0


def test_a_property_from_another_workspace_is_not_found_and_no_run_is_created(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    response = start(login(MANAGER_A), {"property_id": str(world.prop_b.id)})

    assert response.status_code == 404
    assert count_runs(db_session, world.ws_a) == 0


def test_a_body_that_names_a_workspace_is_refused(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    manager = login(MANAGER_A)
    response = manager.post(
        START, json={"workspace_id": str(world.ws_b.id)}, headers=csrf(manager)
    )

    assert response.status_code == 422
    assert count_runs(db_session, world.ws_a) == 0


def test_runs_are_listed_newest_first_with_paging_and_only_for_the_callers_workspace(
    world: World, login: Callable[[str], TestClient]
) -> None:
    manager = login(MANAGER_A)
    first = start(manager).json()["id"]
    second = start(manager).json()["id"]
    foreign = login(MANAGER_B)
    foreign_run = start(foreign).json()["id"]

    mine = login(VIEWER_A).get(RUNS).json()  # a viewer may read
    theirs = login(MANAGER_B).get(RUNS).json()
    page = login(VIEWER_A).get(RUNS, params={"limit": 1}).json()

    assert mine["total"] == 2
    assert [item["id"] for item in mine["items"]] == [second, first]
    assert [item["id"] for item in theirs["items"]] == [foreign_run]
    assert [item["id"] for item in page["items"]] == [second]
    assert page["total"] == 2
    assert "steps" not in mine["items"][0]  # the list is a summary


def test_the_list_can_be_filtered_by_workflow(world: World, login: Callable[[str], TestClient]) -> None:
    start(login(MANAGER_A))
    viewer = login(VIEWER_A)

    assert viewer.get(RUNS, params={"code": "expiry_review"}).json()["total"] == 1
    assert viewer.get(RUNS, params={"code": "something_else"}).json()["total"] == 0


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}])
def test_paging_limits_are_enforced(
    world: World, login: Callable[[str], TestClient], params: dict[str, int]
) -> None:
    assert login(VIEWER_A).get(RUNS, params=params).status_code == 422


def test_a_run_can_be_read_with_its_steps_by_its_workspace_only(
    world: World, login: Callable[[str], TestClient]
) -> None:
    run_id = start(login(MANAGER_A)).json()["id"]

    mine = login(VIEWER_A).get(f"{RUNS}/{run_id}")
    other = login(MANAGER_B).get(f"{RUNS}/{run_id}")

    assert mine.status_code == 200
    assert mine.json()["id"] == run_id
    assert len(mine.json()["steps"]) == 3
    assert mine.json()["output_summary"]["total"] == 0
    assert other.status_code == 404


def test_an_unknown_run_is_not_found_and_a_bad_id_is_refused(
    world: World, login: Callable[[str], TestClient]
) -> None:
    viewer = login(VIEWER_A)

    assert viewer.get(f"{RUNS}/{uuid.uuid4()}").status_code == 404
    assert viewer.get(f"{RUNS}/not-a-uuid").status_code == 422


def test_the_window_in_a_run_starts_from_the_servers_today(
    world: World, login: Callable[[str], TestClient]
) -> None:
    body = start(login(MANAGER_A), {"within_days": 30}).json()

    find = body["steps"][0]
    assert find["input_summary"]["from"] == TODAY.isoformat()
    assert find["input_summary"]["to"] == (TODAY + timedelta(days=30)).isoformat()

def test_the_reminder_workflow_is_enabled_and_can_be_started(
    world: World, login: Callable[[str], TestClient]
) -> None:
    manager = login(MANAGER_A)

    listed = {item["code"]: item for item in manager.get("/api/v1/workflows").json()}
    response = start(manager, code="reminder_draft")

    body = response.json()
    assert listed["reminder_draft"]["enabled"] is True
    assert response.status_code == 201
    assert body["status"] == "succeeded"
    assert [s["step_key"] for s in body["steps"]] == [
        "find_overdue",
        "build_drafts",
        "save_drafts",
        "prepare",
    ]
    assert body["output_summary"]["drafts_created"] == 0  # nothing is overdue in this world


def test_a_started_reminder_run_saves_a_pending_draft_for_an_overdue_property(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    db_session.add(
        PropertyLedgerEntry(
            workspace_id=world.ws_a.id,
            property_id=world.prop_a.id,
            entry_type="charge",
            amount=Decimal("100.00"),
            currency_code="INR",
            due_date=date(2026, 10, 1),
        )
    )
    db_session.flush()
    manager = login(MANAGER_A)

    body = start(manager, code="reminder_draft").json()

    assert body["output_summary"]["drafts_created"] == 1
    queue = login(VIEWER_A).get("/api/v1/approvals").json()
    assert queue["total"] == 1
    assert queue["items"][0]["target_id"] == str(world.prop_a.id)
    assert queue["items"][0]["status"] == "pending"
    assert queue["items"][0]["workflow_run_id"] == body["id"]


def test_the_reminder_workflow_refuses_settings_it_does_not_have(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    response = start(login(MANAGER_A), {"within_days": 30}, code="reminder_draft")

    assert response.status_code == 422
    assert count_runs(db_session, world.ws_a) == 0


def test_the_reminder_workflow_can_be_limited_to_one_property(
    world: World, login: Callable[[str], TestClient]
) -> None:
    body = start(login(MANAGER_A), {"property_id": str(world.prop_a.id)}, code="reminder_draft").json()

    assert body["property_id"] == str(world.prop_a.id)
    assert body["output_summary"]["properties_checked"] == 1