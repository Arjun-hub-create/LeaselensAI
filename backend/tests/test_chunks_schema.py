import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.config import settings
from app.db.session import get_engine
from app.db.vector import to_db

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

DIMENSIONS = 768


@pytest.fixture
def connection() -> Iterator[Connection]:
    """A connection whose changes are always rolled back."""
    with get_engine().connect() as conn:
        transaction = conn.begin()
        try:
            yield conn
        finally:
            transaction.rollback()


def vector_text(position: int = 0, size: int = DIMENSIONS) -> str:
    """A unit vector with a 1.0 at `position`, in the text form pgvector reads."""
    values = [0.0] * size
    values[position] = 1.0
    result = to_db(values, size)
    assert result is not None
    return result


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


def make_document(conn: Connection, ws: uuid.UUID, user: uuid.UUID) -> uuid.UUID:
    token = uuid.uuid4().hex
    return conn.execute(
        text(
            "INSERT INTO documents (workspace_id, uploaded_by, original_filename, mime_type, "
            "file_size_bytes, sha256, storage_key) "
            "VALUES (:w, :u, 'f.pdf', 'application/pdf', 10, :sha, :key) RETURNING id"
        ),
        {"w": ws, "u": user, "sha": token * 2, "key": f"key-{token}"},
    ).scalar_one()


def add_chunk(
    conn: Connection,
    ws: uuid.UUID,
    document: uuid.UUID,
    *,
    chunk_index: int = 0,
    page_start: int = 1,
    page_end: int = 1,
    embedding: str | None = None,
) -> None:
    conn.execute(
        text(
            "INSERT INTO document_chunks (workspace_id, document_id, chunk_index, page_start, "
            "page_end, chunk_text, token_count, embedding, embedding_model) "
            "VALUES (:w, :d, :i, :ps, :pe, 'some text', 10, CAST(:e AS vector), 'test-embed')"
        ),
        {
            "w": ws,
            "d": document,
            "i": chunk_index,
            "ps": page_start,
            "pe": page_end,
            "e": embedding,
        },
    )


def test_a_chunk_with_a_768_number_vector_is_stored(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    document = make_document(connection, ws, make_user(connection))

    add_chunk(connection, ws, document, embedding=vector_text())  # must not raise

    count = connection.execute(text("SELECT count(*) FROM document_chunks")).scalar_one()
    assert count == 1


def test_a_vector_of_another_size_is_refused_by_the_database(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    document = make_document(connection, ws, make_user(connection))

    with pytest.raises(DBAPIError), connection.begin_nested():
        add_chunk(connection, ws, document, embedding=vector_text(size=3))


def test_a_chunk_must_have_an_embedding(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    document = make_document(connection, ws, make_user(connection))

    with pytest.raises(IntegrityError), connection.begin_nested():
        add_chunk(connection, ws, document, embedding=None)


def test_chunk_index_cannot_be_negative(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    document = make_document(connection, ws, make_user(connection))

    add_chunk(connection, ws, document, chunk_index=0, embedding=vector_text())
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_chunk(connection, ws, document, chunk_index=-1, embedding=vector_text())


def test_the_page_range_must_start_at_one_and_not_run_backwards(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    document = make_document(connection, ws, make_user(connection))

    add_chunk(connection, ws, document, chunk_index=0, page_start=2, page_end=3, embedding=vector_text())
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_chunk(connection, ws, document, chunk_index=1, page_start=0, page_end=1, embedding=vector_text())
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_chunk(connection, ws, document, chunk_index=1, page_start=3, page_end=2, embedding=vector_text())


def test_a_document_cannot_have_the_same_chunk_index_twice(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    first = make_document(connection, ws, user)
    second = make_document(connection, ws, user)

    add_chunk(connection, ws, first, chunk_index=0, embedding=vector_text())
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_chunk(connection, ws, first, chunk_index=0, embedding=vector_text())
    add_chunk(connection, ws, second, chunk_index=0, embedding=vector_text())  # another document is fine


def test_a_chunk_cannot_point_at_another_workspaces_document(connection: Connection) -> None:
    ws_a = make_workspace(connection, "ws-a")
    ws_b = make_workspace(connection, "ws-b")
    document_in_a = make_document(connection, ws_a, make_user(connection))

    add_chunk(connection, ws_a, document_in_a, embedding=vector_text())  # same workspace: fine
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_chunk(connection, ws_b, document_in_a, chunk_index=1, embedding=vector_text())


def test_the_database_can_measure_cosine_distance(connection: Connection) -> None:
    same = connection.execute(
        text("SELECT CAST(:a AS vector) <=> CAST(:b AS vector)"),
        {"a": vector_text(0), "b": vector_text(0)},
    ).scalar_one()
    unrelated = connection.execute(
        text("SELECT CAST(:a AS vector) <=> CAST(:b AS vector)"),
        {"a": vector_text(0), "b": vector_text(1)},
    ).scalar_one()

    assert same == pytest.approx(0.0, abs=1e-6)
    assert unrelated == pytest.approx(1.0, abs=1e-6)