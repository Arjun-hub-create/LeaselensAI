import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db.session import get_engine

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")


@pytest.fixture
def connection() -> Iterator[Connection]:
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


def make_session(conn: Connection, ws: uuid.UUID) -> uuid.UUID:
    user = conn.execute(
        text(
            "INSERT INTO users (email, display_name, password_hash) "
            "VALUES (:e, 'U', 'x') RETURNING id"
        ),
        {"e": f"{uuid.uuid4()}@example.com"},
    ).scalar_one()
    return conn.execute(
        text("INSERT INTO agent_sessions (workspace_id, user_id) VALUES (:w, :u) RETURNING id"),
        {"w": ws, "u": user},
    ).scalar_one()


def add_message(
    conn: Connection,
    ws: uuid.UUID,
    session: uuid.UUID,
    *,
    role: str = "user",
    content: str = "hello",
    stop_reason: str | None = None,
    model_calls: int | None = None,
) -> uuid.UUID:
    return conn.execute(
        text(
            "INSERT INTO agent_messages (workspace_id, session_id, role, content, stop_reason, model_calls) "
            "VALUES (:w, :s, :r, :c, :sr, :mc) RETURNING id"
        ),
        {"w": ws, "s": session, "r": role, "c": content, "sr": stop_reason, "mc": model_calls},
    ).scalar_one()


def test_a_user_message_and_an_assistant_reply_are_stored(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    session = make_session(connection, ws)

    add_message(connection, ws, session)
    add_message(connection, ws, session, role="assistant", stop_reason="answered", model_calls=1)


@pytest.mark.parametrize(
    "fields",
    [
        {"role": "system"},
        {"content": ""},
        {"content": "x" * 8001},
        {"role": "user", "stop_reason": "answered"},  # a user message carries no statistics
        {"role": "user", "model_calls": 1},
        {"role": "assistant", "stop_reason": None},  # a reply must say why it stopped
        {"role": "assistant", "stop_reason": "just_because"},
        {"role": "assistant", "stop_reason": "answered", "model_calls": -1},
    ],
)
def test_malformed_messages_are_refused(connection: Connection, fields: dict[str, object]) -> None:
    ws = make_workspace(connection, "ws-a")
    session = make_session(connection, ws)

    with pytest.raises(IntegrityError), connection.begin_nested():
        add_message(connection, ws, session, **fields)  # type: ignore[arg-type]


def test_a_message_cannot_point_at_another_workspaces_session(connection: Connection) -> None:
    ws_a = make_workspace(connection, "ws-a")
    ws_b = make_workspace(connection, "ws-b")
    session_in_a = make_session(connection, ws_a)

    add_message(connection, ws_a, session_in_a)  # same workspace: fine
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_message(connection, ws_b, session_in_a)


def test_a_tool_call_cannot_point_at_another_workspaces_message(connection: Connection) -> None:
    ws_a = make_workspace(connection, "ws-a")
    ws_b = make_workspace(connection, "ws-b")
    session_in_a = make_session(connection, ws_a)
    session_in_b = make_session(connection, ws_b)
    message_in_a = add_message(connection, ws_a, session_in_a)

    sql = text(
        "INSERT INTO agent_tool_calls (workspace_id, session_id, message_id, tool_name, status, "
        "started_at, finished_at) VALUES (:w, :s, :m, 'get_x', 'ok', now(), now())"
    )
    connection.execute(sql, {"w": ws_a, "s": session_in_a, "m": message_in_a})  # fine
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(sql, {"w": ws_b, "s": session_in_b, "m": message_in_a})