import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db.session import get_engine

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")


@pytest.fixture
def connection() -> Iterator[Connection]:
    """A connection whose changes are always rolled back."""
    with get_engine().connect() as conn:
        transaction = conn.begin()
        try:
            yield conn
        finally:
            transaction.rollback()


def make_workspace(conn: Connection, slug: str) -> uuid.UUID:
    return conn.execute(
        text("INSERT INTO workspaces (name, slug) VALUES ('Test', :slug) RETURNING id"),
        {"slug": slug},
    ).scalar_one()


def make_user(conn: Connection) -> uuid.UUID:
    return conn.execute(
        text(
            "INSERT INTO users (email, display_name, password_hash) "
            "VALUES (:email, 'U', 'not-a-real-hash') RETURNING id"
        ),
        {"email": f"{uuid.uuid4()}@example.com"},
    ).scalar_one()


def make_run(conn: Connection, ws: uuid.UUID, user: uuid.UUID) -> uuid.UUID:
    return conn.execute(
        text(
            "INSERT INTO workflow_runs (workspace_id, workflow_code, workflow_version, triggered_by, "
            "status, started_at) VALUES (:w, 'test', 1, :u, 'running', now()) RETURNING id"
        ),
        {"w": ws, "u": user},
    ).scalar_one()


def add_approval(
    conn: Connection,
    ws: uuid.UUID,
    user: uuid.UUID,
    *,
    target: uuid.UUID | None = None,
    action: str = "reminder_draft",
    status: str = "pending",
    decided: bool = False,
    note: str | None = None,
    run: uuid.UUID | None = None,
) -> None:
    conn.execute(
        text(
            "INSERT INTO approval_requests (workspace_id, requested_by, target_type, target_id, "
            "action_type, proposed_payload_json, status, decision_by, decision_at, decision_note, "
            "workflow_run_id) "
            "VALUES (:w, :u, 'property', :t, :a, CAST(:p AS jsonb), :s, :db, :da, :n, :r)"
        ),
        {
            "w": ws,
            "u": user,
            "t": target or uuid.uuid4(),
            "a": action,
            "p": json.dumps({}),
            "s": status,
            "db": user if decided else None,
            "da": datetime.now(UTC) if decided else None,
            "n": note,
            "r": run,
        },
    )


def test_a_new_request_can_be_pending(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    add_approval(connection, ws, make_user(connection))

    count = connection.execute(text("SELECT count(*) FROM approval_requests")).scalar_one()
    assert count == 1


def test_an_unknown_status_is_refused(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_approval(connection, ws, user, status="maybe")


def test_a_pending_request_cannot_already_have_a_decision(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_approval(connection, ws, user, status="pending", decided=True)


@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_a_decided_request_must_say_who_and_when(connection: Connection, status: str) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_approval(connection, ws, user, status=status, decided=False, note="x")
    add_approval(connection, ws, user, status=status, decided=True, note="x")  # fine


def test_a_rejection_needs_a_reason(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_approval(connection, ws, user, status="rejected", decided=True, note=None)
    add_approval(connection, ws, user, status="approved", decided=True, note=None)  # approving needs none


@pytest.mark.parametrize("status", ["expired", "cancelled"])
def test_expired_and_cancelled_requests_need_no_decision(connection: Connection, status: str) -> None:
    ws = make_workspace(connection, "ws-a")
    add_approval(connection, ws, make_user(connection), status=status)


def test_only_one_request_can_be_pending_for_the_same_target(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    target = uuid.uuid4()

    add_approval(connection, ws, user, target=target)
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_approval(connection, ws, user, target=target)
    add_approval(connection, ws, user, target=uuid.uuid4())  # another target is fine
    add_approval(connection, ws, user, target=target, action="another_action")  # another action is fine


def test_a_new_pending_request_is_allowed_once_the_old_one_is_decided(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    target = uuid.uuid4()

    add_approval(connection, ws, user, target=target, status="approved", decided=True)
    add_approval(connection, ws, user, target=target, status="rejected", decided=True, note="no")
    add_approval(connection, ws, user, target=target)  # a fresh pending one is fine


def test_the_same_target_can_be_pending_in_two_workspaces(connection: Connection) -> None:
    ws_a = make_workspace(connection, "ws-a")
    ws_b = make_workspace(connection, "ws-b")
    user = make_user(connection)
    target = uuid.uuid4()

    add_approval(connection, ws_a, user, target=target)
    add_approval(connection, ws_b, user, target=target)


def test_a_request_cannot_point_at_another_workspaces_run(connection: Connection) -> None:
    ws_a = make_workspace(connection, "ws-a")
    ws_b = make_workspace(connection, "ws-b")
    user = make_user(connection)
    run_in_a = make_run(connection, ws_a, user)

    add_approval(connection, ws_a, user, run=run_in_a)  # same workspace: fine
    add_approval(connection, ws_b, user, run=None)  # no run: fine
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_approval(connection, ws_b, user, run=run_in_a)