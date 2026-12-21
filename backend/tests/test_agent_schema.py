import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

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
        text("INSERT INTO workspaces (name, slug) VALUES ('Test', :slug) RETURNING id"), {"slug": slug}
    ).scalar_one()


def make_user(conn: Connection) -> uuid.UUID:
    return conn.execute(
        text(
            "INSERT INTO users (email, display_name, password_hash) "
            "VALUES (:email, 'U', 'not-a-real-hash') RETURNING id"
        ),
        {"email": f"{uuid.uuid4()}@example.com"},
    ).scalar_one()


def make_session(conn: Connection, ws: uuid.UUID, user: uuid.UUID, status: str = "active") -> uuid.UUID:
    return conn.execute(
        text(
            "INSERT INTO agent_sessions (workspace_id, user_id, status) VALUES (:w, :u, :s) RETURNING id"
        ),
        {"w": ws, "u": user, "s": status},
    ).scalar_one()


def make_approval(conn: Connection, ws: uuid.UUID, user: uuid.UUID) -> uuid.UUID:
    return conn.execute(
        text(
            "INSERT INTO approval_requests (workspace_id, requested_by, target_type, target_id, "
            "action_type, proposed_payload_json, status) "
            "VALUES (:w, :u, 'property', :t, 'reminder_draft', CAST(:p AS jsonb), 'pending') RETURNING id"
        ),
        {"w": ws, "u": user, "t": uuid.uuid4(), "p": json.dumps({})},
    ).scalar_one()


def add_call(
    conn: Connection,
    ws: uuid.UUID,
    session: uuid.UUID,
    *,
    status: str = "ok",
    error: str | None = None,
    approval: uuid.UUID | None = None,
    finished_offset: int = 0,
) -> None:
    started = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
    conn.execute(
        text(
            "INSERT INTO agent_tool_calls (workspace_id, session_id, tool_name, status, error_code, "
            "approval_request_id, started_at, finished_at) "
            "VALUES (:w, :s, 'get_x', :st, :e, :a, :b, :f)"
        ),
        {
            "w": ws, "s": session, "st": status, "e": error, "a": approval,
            "b": started, "f": started + timedelta(seconds=finished_offset),
        },
    )


def test_a_session_and_an_ok_call_are_stored_with_defaults(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    session = make_session(connection, ws, make_user(connection))

    add_call(connection, ws, session)

    row = connection.execute(
        text("SELECT arguments_json, result_summary_json, error_code FROM agent_tool_calls")
    ).one()
    assert row.arguments_json == {}
    assert row.result_summary_json == {}
    assert row.error_code is None


def test_an_unknown_session_status_is_refused(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)

    make_session(connection, ws, user, status="closed")  # fine
    with pytest.raises(IntegrityError), connection.begin_nested():
        make_session(connection, ws, user, status="paused")


def test_an_unknown_call_status_is_refused(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    session = make_session(connection, ws, make_user(connection))

    with pytest.raises(IntegrityError), connection.begin_nested():
        add_call(connection, ws, session, status="maybe", error="X")


@pytest.mark.parametrize("status", ["denied", "invalid", "error"])
def test_a_failed_call_must_say_why(connection: Connection, status: str) -> None:
    ws = make_workspace(connection, "ws-a")
    session = make_session(connection, ws, make_user(connection))

    with pytest.raises(IntegrityError), connection.begin_nested():
        add_call(connection, ws, session, status=status, error=None)
    add_call(connection, ws, session, status=status, error="SOME_CODE")  # fine


def test_a_call_cannot_finish_before_it_started(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    session = make_session(connection, ws, make_user(connection))

    add_call(connection, ws, session, finished_offset=0)
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_call(connection, ws, session, finished_offset=-1)


def test_a_call_cannot_point_at_another_workspaces_session(connection: Connection) -> None:
    ws_a = make_workspace(connection, "ws-a")
    ws_b = make_workspace(connection, "ws-b")
    session_in_a = make_session(connection, ws_a, make_user(connection))

    add_call(connection, ws_a, session_in_a)  # same workspace: fine
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_call(connection, ws_b, session_in_a)


def test_a_call_cannot_point_at_another_workspaces_approval_request(connection: Connection) -> None:
    ws_a = make_workspace(connection, "ws-a")
    ws_b = make_workspace(connection, "ws-b")
    user = make_user(connection)
    approval_in_a = make_approval(connection, ws_a, user)
    session_in_a = make_session(connection, ws_a, user)
    session_in_b = make_session(connection, ws_b, user)

    add_call(connection, ws_a, session_in_a, approval=approval_in_a)  # same workspace: fine
    add_call(connection, ws_b, session_in_b, approval=None)  # no approval: fine
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_call(connection, ws_b, session_in_b, approval=approval_in_a)