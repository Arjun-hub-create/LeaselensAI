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


def make_property(conn: Connection, ws: uuid.UUID) -> uuid.UUID:
    return conn.execute(
        text(
            "INSERT INTO properties (workspace_id, property_code, name, property_type, city, country_code) "
            "VALUES (:w, 'P-1', 'Test', 'residential', 'Pune', 'IN') RETURNING id"
        ),
        {"w": ws},
    ).scalar_one()


def add_query(
    conn: Connection,
    ws: uuid.UUID,
    user: uuid.UUID,
    *,
    status: str = "insufficient_evidence",
    answer: str | None = None,
    error: str | None = None,
    property_id: uuid.UUID | None = None,
    question_hash: str = "a" * 64,
    top_k: int = 6,
    latency: int = 10,
) -> None:
    conn.execute(
        text(
            "INSERT INTO knowledge_queries (workspace_id, user_id, property_id, question_hash, status, "
            "answer_text, error_code, chat_model, embed_model, prompt_version, top_k, latency_ms) "
            "VALUES (:w, :u, :p, :h, :s, :a, :e, 'chat', 'embed', 'v1', :k, :l)"
        ),
        {
            "w": ws, "u": user, "p": property_id, "h": question_hash,
            "s": status, "a": answer, "e": error, "k": top_k, "l": latency,
        },
    )


def test_a_trace_gets_sensible_defaults(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    add_query(connection, ws, make_user(connection))

    row = connection.execute(
        text(
            "SELECT notes, retrieved_chunk_ids, cited_chunk_ids, question_text, top_score "
            "FROM knowledge_queries"
        )
    ).one()
    assert row.notes == []
    assert row.retrieved_chunk_ids == []
    assert row.cited_chunk_ids == []
    assert row.question_text is None  # private by default
    assert row.top_score is None


def test_an_unknown_status_is_refused(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_query(connection, ws, user, status="maybe")


def test_an_answered_query_must_have_an_answer(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_query(connection, ws, user, status="answered", answer=None)
    add_query(connection, ws, user, status="answered", answer="It expires on 30 June 2027.")


def test_a_failed_query_must_say_why(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_query(connection, ws, user, status="failed", error=None)
    add_query(connection, ws, user, status="failed", error="OLLAMA_TIMEOUT")


@pytest.mark.parametrize("bad_hash", ["short", "A" * 64, "g" * 64, "a" * 65])
def test_the_question_hash_must_be_64_lowercase_hex_characters(
    connection: Connection, bad_hash: str
) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_query(connection, ws, user, question_hash=bad_hash)


@pytest.mark.parametrize("top_k", [0, -1, 51])
def test_top_k_must_be_between_1_and_50(connection: Connection, top_k: int) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_query(connection, ws, user, top_k=top_k)


def test_latency_cannot_be_negative(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_query(connection, ws, user, latency=-1)
    add_query(connection, ws, user, latency=0)


def test_a_trace_cannot_point_at_another_workspaces_property(connection: Connection) -> None:
    ws_a = make_workspace(connection, "ws-a")
    ws_b = make_workspace(connection, "ws-b")
    user = make_user(connection)
    property_in_a = make_property(connection, ws_a)

    add_query(connection, ws_a, user, property_id=property_in_a)  # same workspace: fine
    add_query(connection, ws_b, user, property_id=None)  # no property: fine
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_query(connection, ws_b, user, property_id=property_in_a)