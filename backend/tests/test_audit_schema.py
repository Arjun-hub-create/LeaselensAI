import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import DataError, IntegrityError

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


def add_event(
    conn: Connection,
    *,
    action: str = "property.create",
    outcome: str = "ok",
    status_code: int | None = 200,
    workspace: uuid.UUID | None = None,
    actor: uuid.UUID | None = None,
) -> None:
    conn.execute(
        text(
            "INSERT INTO audit_logs (workspace_id, actor_user_id, action, outcome, status_code) "
            "VALUES (:w, :a, :act, :o, :s)"
        ),
        {"w": workspace, "a": actor, "act": action, "o": outcome, "s": status_code},
    )


def test_an_event_needs_no_workspace_or_actor_and_gets_defaults(connection: Connection) -> None:
    add_event(connection)
    row = connection.execute(
        text("SELECT details_json, workspace_id, actor_user_id FROM audit_logs")
    ).one()
    assert row.details_json == {}
    assert row.workspace_id is None
    assert row.actor_user_id is None


@pytest.mark.parametrize("outcome", ["ok", "denied", "failed"])
def test_the_three_outcomes_are_accepted(connection: Connection, outcome: str) -> None:
    add_event(connection, outcome=outcome)


def test_an_unknown_outcome_is_refused(connection: Connection) -> None:
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_event(connection, outcome="maybe")


@pytest.mark.parametrize("action", ["", "x" * 121])
def test_an_action_must_be_between_1_and_120_characters(
    connection: Connection, action: str
) -> None:
    with pytest.raises((IntegrityError, DataError)), connection.begin_nested():
        add_event(connection, action=action)


@pytest.mark.parametrize("code", [99, 600, -1])
def test_a_status_code_must_be_a_real_http_code(
    connection: Connection, code: int
) -> None:
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_event(connection, status_code=code)


def test_a_workspace_or_actor_that_does_not_exist_is_refused(
    connection: Connection,
) -> None:
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_event(connection, workspace=uuid.uuid4())
    with pytest.raises(IntegrityError), connection.begin_nested():
        add_event(connection, actor=uuid.uuid4())
