import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import ApprovalRequest, AuditLog, User, Workspace

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

PASSWORD = "correct horse battery staple"
ADMIN_A = "a-admin@example.com"
MANAGER_A = "a-manager@example.com"
REVIEWER_A = "a-reviewer@example.com"
VIEWER_A = "a-viewer@example.com"
MANAGER_B = "b-manager@example.com"
LOGIN = "/api/v1/auth/login"
AUDIT = "/api/v1/audit-logs"
PROPERTIES = "/api/v1/properties"
BASE = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@dataclass
class World:
    ws_a: Workspace
    ws_b: Workspace
    admin: User
    manager: User
    reviewer: User
    viewer: User


@pytest.fixture
def world(
    make_workspace: Callable[[str], Workspace],
    make_user: Callable[[str, Workspace, str], User],
) -> World:
    ws_a = make_workspace("ws-a")
    ws_b = make_workspace("ws-b")
    make_user(MANAGER_B, ws_b, "property_manager")
    return World(
        ws_a=ws_a,
        ws_b=ws_b,
        admin=make_user(ADMIN_A, ws_a, "admin"),
        manager=make_user(MANAGER_A, ws_a, "property_manager"),
        reviewer=make_user(REVIEWER_A, ws_a, "reviewer"),
        viewer=make_user(VIEWER_A, ws_a, "viewer"),
    )


def csrf(test_client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": test_client.cookies.get(settings.csrf_cookie_name) or ""}


def events(db: Session, **filters: Any) -> list[AuditLog]:
    query = select(AuditLog).order_by(AuditLog.created_at, AuditLog.id)
    for key, value in filters.items():
        query = query.where(getattr(AuditLog, key) == value)
    return list(db.execute(query).scalars())


def create_property(test_client: TestClient, name: str = "Audit House") -> Response:
    body = {
        "property_code": f"AUD-{uuid.uuid4().hex[:6]}",
        "name": name,
        "property_type": "residential",
        "city": "Pune",
        "country_code": "IN",
        "address": {"line1": "1 Example Road"},
    }
    return test_client.post(PROPERTIES, json=body, headers=csrf(test_client))


def test_a_state_changing_request_is_recorded(
    world: World,
    login: Callable[[str], TestClient],
    db_session: Session,
) -> None:
    response = create_property(login(MANAGER_A))
    assert response.status_code == 201
    (event,) = events(db_session, action="property.create")
    assert event.workspace_id == world.ws_a.id
    assert event.actor_user_id == world.manager.id
    assert event.actor_role == "property_manager"
    assert event.outcome == "ok"
    assert event.resource_type == "properties"


def test_a_refused_request_is_recorded_as_denied(
    world: World,
    login: Callable[[str], TestClient],
    db_session: Session,
) -> None:
    response = create_property(login(VIEWER_A))
    assert response.status_code == 403
    (event,) = events(db_session, action="property.create")
    assert (event.outcome, event.status_code) == ("denied", 403)
    assert event.actor_user_id == world.viewer.id


def test_a_missing_property_is_recorded_as_failed(
    world: World,
    login: Callable[[str], TestClient],
    db_session: Session,
) -> None:
    missing = uuid.uuid4()
    manager = login(MANAGER_A)
    response = manager.patch(
        f"{PROPERTIES}/{missing}",
        json={"name": "New name"},
        headers=csrf(manager),
    )
    assert response.status_code == 404
    (event,) = events(db_session, action="property.update")
    assert (event.outcome, event.status_code) == ("failed", 404)
    assert event.resource_id == missing


def test_invalid_data_is_recorded_as_failed(
    world: World,
    login: Callable[[str], TestClient],
    db_session: Session,
) -> None:
    manager = login(MANAGER_A)
    response = manager.post(PROPERTIES, json={}, headers=csrf(manager))
    assert response.status_code == 422
    (event,) = events(db_session, action="property.create")
    assert (event.outcome, event.status_code) == ("failed", 422)


def test_a_request_from_nobody_is_recorded(
    world: World,
    client: TestClient,
    db_session: Session,
) -> None:
    response = client.post(PROPERTIES, json={})
    assert response.status_code == 401
    (event,) = events(db_session, action="property.create", workspace_id=None)
    assert event.actor_user_id is None
    assert (event.outcome, event.status_code) == ("denied", 401)


def test_reads_are_not_recorded(
    world: World,
    login: Callable[[str], TestClient],
    db_session: Session,
) -> None:
    manager = login(MANAGER_A)
    before = db_session.execute(select(func.count()).select_from(AuditLog)).scalar_one()
    manager.get(PROPERTIES)
    manager.get("/api/v1/auth/me")
    manager.get("/api/v1/workflows")
    assert db_session.execute(select(func.count()).select_from(AuditLog)).scalar_one() == before


def test_nothing_from_request_body_is_stored(
    world: World,
    login: Callable[[str], TestClient],
    db_session: Session,
) -> None:
    create_property(login(MANAGER_A), name="SECRET-NAME-123")
    everything = " ".join(
        f"{e.action} {e.resource_type} {e.details_json} {e.actor_role}"
        for e in events(db_session)
    )
    assert "SECRET-NAME-123" not in everything
    assert "1 Example Road" not in everything


def test_a_decision_on_an_approval_names_the_approval(
    world: World,
    login: Callable[[str], TestClient],
    db_session: Session,
) -> None:
    request = ApprovalRequest(
        workspace_id=world.ws_a.id,
        requested_by=world.manager.id,
        target_type="property",
        target_id=uuid.uuid4(),
        action_type="reminder_draft",
        proposed_payload_json={},
        status="pending",
    )
    db_session.add(request)
    db_session.flush()
    reviewer = login(REVIEWER_A)
    response = reviewer.post(
        f"/api/v1/approvals/{request.id}/decision",
        json={"decision": "reject", "note": "Not needed."},
        headers=csrf(reviewer),
    )
    assert response.status_code == 200
    (event,) = events(db_session, action="approval.decide")
    assert event.resource_type == "approvals"
    assert event.resource_id == request.id
    assert event.actor_user_id == world.reviewer.id
    assert event.outcome == "ok"


def test_a_failed_audit_write_does_not_break_request(
    world: World,
    login: Callable[[str], TestClient],
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = login(MANAGER_A)

    class Broken:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise RuntimeError("the audit store is down")

    monkeypatch.setattr("app.audit.Session", Broken)
    response = create_property(manager)
    assert response.status_code == 201
    assert events(db_session, action="property.create") == []


def test_successful_login_is_recorded(
    world: World, client: TestClient, db_session: Session
) -> None:
    response = client.post(LOGIN, json={"email": MANAGER_A, "password": PASSWORD})
    assert response.status_code == 200
    event = next(
        e
        for e in events(db_session, action="auth.login")
        if e.actor_user_id == world.manager.id
    )
    assert event.workspace_id == world.ws_a.id
    assert event.actor_role == "property_manager"
    assert event.outcome == "ok"


def test_wrong_password_for_real_account_is_recorded(
    world: World, client: TestClient, db_session: Session
) -> None:
    response = client.post(LOGIN, json={"email": MANAGER_A, "password": "wrong password"})
    assert response.status_code == 401
    (event,) = events(db_session, action="auth.login_failed")
    assert event.workspace_id == world.ws_a.id
    assert event.actor_user_id is None
    assert event.resource_type == "users"
    assert event.resource_id == world.manager.id
    assert (event.outcome, event.status_code) == ("denied", 401)
    assert event.details_json == {"reason": "bad_password"}
    assert MANAGER_A not in str(event.details_json)


def test_unknown_email_login_is_not_recorded(
    world: World, client: TestClient, db_session: Session
) -> None:
    client.post(LOGIN, json={"email": "ghost@example.com", "password": "wrong password"})
    assert events(db_session, action="auth.login_failed") == []


def add_event(
    db: Session,
    workspace: Workspace,
    *,
    action: str,
    outcome: str = "ok",
    minutes: int = 0,
    actor: User | None = None,
) -> AuditLog:
    row = AuditLog(
        workspace_id=workspace.id,
        actor_user_id=actor.id if actor else None,
        actor_role="property_manager" if actor else None,
        action=action,
        outcome=outcome,
        status_code=200,
        created_at=BASE + timedelta(minutes=minutes),
    )
    db.add(row)
    db.flush()
    return row


@pytest.mark.parametrize(
    ("email", "allowed"),
    [
        (ADMIN_A, True),
        (REVIEWER_A, True),
        (MANAGER_A, False),
        (VIEWER_A, False),
    ],
)
def test_only_admins_and_reviewers_can_read(
    world: World,
    login: Callable[[str], TestClient],
    email: str,
    allowed: bool,
) -> None:
    assert login(email).get(AUDIT).status_code == (200 if allowed else 403)


def test_audit_log_requires_login(client: TestClient) -> None:
    assert client.get(AUDIT).status_code == 401


def test_log_is_scoped_newest_first_with_actor_names(
    world: World,
    login: Callable[[str], TestClient],
    db_session: Session,
) -> None:
    add_event(db_session, world.ws_a, action="first.action", minutes=1, actor=world.manager)
    add_event(db_session, world.ws_a, action="second.action", minutes=2)
    add_event(db_session, world.ws_b, action="foreign.action", minutes=3)
    body = login(ADMIN_A).get(AUDIT, params={"action": "first"}).json()
    everything = login(ADMIN_A).get(AUDIT, params={"limit": 100}).json()
    assert [i["action"] for i in body["items"]] == ["first.action"]
    assert body["items"][0]["actor_name"] == world.manager.display_name
    actions = [i["action"] for i in everything["items"]]
    assert "foreign.action" not in actions
    assert actions.index("second.action") < actions.index("first.action")


def test_log_filters_and_paging(
    world: World,
    login: Callable[[str], TestClient],
    db_session: Session,
) -> None:
    add_event(db_session, world.ws_a, action="approval.decide", outcome="ok", minutes=1)
    add_event(db_session, world.ws_a, action="approval.decide", outcome="denied", minutes=2)
    add_event(db_session, world.ws_a, action="property.create", outcome="failed", minutes=3)
    admin = login(ADMIN_A)

    def count(**params: str) -> int:
        return admin.get(AUDIT, params=params).json()["total"]

    assert count(outcome="denied", action="approval") == 1
    assert count(outcome="failed") == 1
    assert count(action="approval.") == 2
    assert count(action="100%") == 0
    assert admin.get(AUDIT, params={"outcome": "bogus"}).status_code == 422

    for minute in range(5):
        add_event(db_session, world.ws_a, action="paged.action", minutes=minute)
    first = admin.get(AUDIT, params={"action": "paged", "limit": 2}).json()
    last = admin.get(AUDIT, params={"action": "paged", "limit": 2, "offset": 4}).json()
    assert (first["total"], len(first["items"])) == (5, 2)
    assert len(last["items"]) == 1
    for params in ({"limit": 0}, {"limit": 101}, {"offset": -1}):
        assert admin.get(AUDIT, params=params).status_code == 422
