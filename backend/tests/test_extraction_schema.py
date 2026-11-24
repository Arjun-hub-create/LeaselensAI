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


def make_document(conn: Connection, ws: uuid.UUID, user: uuid.UUID, sha_char: str) -> uuid.UUID:
    return conn.execute(
        text(
            "INSERT INTO documents (workspace_id, uploaded_by, original_filename, mime_type, "
            "file_size_bytes, sha256, storage_key) "
            "VALUES (:w, :u, 'f.pdf', 'application/pdf', 10, :sha, :key) RETURNING id"
        ),
        {"w": ws, "u": user, "sha": sha_char * 64, "key": f"key-{uuid.uuid4()}"},
    ).scalar_one()


def make_run(
    conn: Connection, ws: uuid.UUID, document: uuid.UUID, status: str | None = None
) -> uuid.UUID:
    if status is None:
        return conn.execute(
            text(
                "INSERT INTO extraction_runs (workspace_id, document_id, model_name, prompt_version) "
                "VALUES (:w, :d, 'qwen3.5:4b', 'test-v1') RETURNING id"
            ),
            {"w": ws, "d": document},
        ).scalar_one()
    return conn.execute(
        text(
            "INSERT INTO extraction_runs (workspace_id, document_id, model_name, prompt_version, status) "
            "VALUES (:w, :d, 'qwen3.5:4b', 'test-v1', :s) RETURNING id"
        ),
        {"w": ws, "d": document, "s": status},
    ).scalar_one()


def add_field(
    conn: Connection,
    ws: uuid.UUID,
    document: uuid.UUID,
    run: uuid.UUID,
    key: str = "policy_number",
    page_number: int | None = 1,
    review_status: str = "pending",
    reviewed_by: uuid.UUID | None = None,
    reviewed_at: datetime | None = None,
) -> None:
    conn.execute(
        text(
            "INSERT INTO extracted_fields (workspace_id, document_id, extraction_run_id, field_key, "
            "value_json, page_number, review_status, reviewed_by, reviewed_at) "
            "VALUES (:w, :d, :r, :k, CAST('{\"raw\": \"x\"}' AS jsonb), :p, :s, :rb, :ra)"
        ),
        {
            "w": ws, "d": document, "r": run, "k": key, "p": page_number,
            "s": review_status, "rb": reviewed_by, "ra": reviewed_at,
        },
    )


def test_defaults_for_a_new_run_and_field(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    document = make_document(connection, ws, make_user(connection), "a")
    run = make_run(connection, ws, document)
    add_field(connection, ws, document, run)

    status = connection.execute(text("SELECT status FROM extraction_runs")).scalar_one()
    stored = connection.execute(text("SELECT review_status, problems FROM extracted_fields")).one()
    assert status == "running"
    assert stored.review_status == "pending"
    assert stored.problems == []


def test_invalid_run_status_is_rejected(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    document = make_document(connection, ws, make_user(connection), "a")
    make_run(connection, ws, document, status="needs_review")  # valid, must not raise
    with pytest.raises(IntegrityError), connection.begin_nested():
        make_run(connection, ws, document, status="done")


def test_invalid_review_status_is_rejected(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    document = make_document(connection, ws, make_user(connection), "a")
    run = make_run(connection, ws, document)
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_field(connection, ws, document, run, review_status="maybe")


def test_a_run_cannot_have_the_same_field_twice_but_another_run_can(
    connection: Connection,
) -> None:
    ws = make_workspace(connection, "ws-a")
    document = make_document(connection, ws, make_user(connection), "a")
    first = make_run(connection, ws, document)
    second = make_run(connection, ws, document)

    add_field(connection, ws, document, first, key="policy_number")
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_field(connection, ws, document, first, key="policy_number")
    add_field(connection, ws, document, second, key="policy_number")  # a new run is fine


def test_a_field_cannot_point_at_another_documents_run(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    doc_a = make_document(connection, ws, user, "a")
    doc_b = make_document(connection, ws, user, "b")
    run_for_a = make_run(connection, ws, doc_a)

    add_field(connection, ws, doc_a, run_for_a)  # consistent: fine
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_field(connection, ws, doc_b, run_for_a)


def test_a_field_cannot_point_at_another_workspaces_run(connection: Connection) -> None:
    ws_a = make_workspace(connection, "ws-a")
    ws_b = make_workspace(connection, "ws-b")
    document = make_document(connection, ws_a, make_user(connection), "a")
    run = make_run(connection, ws_a, document)

    with pytest.raises(IntegrityError), connection.begin_nested():
        add_field(connection, ws_b, document, run)


def test_page_numbers_start_at_one_or_are_empty(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    document = make_document(connection, ws, make_user(connection), "a")
    run = make_run(connection, ws, document)

    add_field(connection, ws, document, run, key="a", page_number=None)  # not found: fine
    add_field(connection, ws, document, run, key="b", page_number=3)
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_field(connection, ws, document, run, key="c", page_number=0)


def test_a_reviewed_field_must_record_who_and_when(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    document = make_document(connection, ws, user, "a")
    run = make_run(connection, ws, document)

    with pytest.raises(IntegrityError), connection.begin_nested():
        add_field(connection, ws, document, run, key="a", review_status="approved")
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_field(
            connection, ws, document, run, key="b", review_status="approved", reviewed_by=user
        )
    add_field(
        connection, ws, document, run, key="c", review_status="approved",
        reviewed_by=user, reviewed_at=datetime.now(UTC),
    )  # complete: fine