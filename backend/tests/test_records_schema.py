import uuid
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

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


def insert_lease(
    conn: Connection,
    ws: uuid.UUID,
    document: uuid.UUID,
    user: uuid.UUID,
    *,
    property_id: uuid.UUID | None = None,
    start: date = date(2026, 1, 1),
    end: date = date(2026, 12, 31),
    rent: Decimal = Decimal("42000.00"),
    currency: str = "INR",
    notice: int | None = None,
) -> None:
    conn.execute(
        text(
            "INSERT INTO leases (workspace_id, property_id, source_document_id, lease_reference, "
            "start_date, end_date, notice_period_days, rent_amount, currency_code, approved_by, approved_at) "
            "VALUES (:w, :p, :d, 'L-1', :s, :e, :n, :r, :c, :u, now())"
        ),
        {
            "w": ws, "p": property_id, "d": document, "s": start, "e": end,
            "n": notice, "r": rent, "c": currency, "u": user,
        },
    )


def insert_policy(
    conn: Connection,
    ws: uuid.UUID,
    document: uuid.UUID,
    user: uuid.UUID,
    *,
    start: date = date(2026, 7, 1),
    end: date = date(2027, 6, 30),
) -> None:
    conn.execute(
        text(
            "INSERT INTO insurance_policies (workspace_id, source_document_id, policy_number, "
            "provider_name, coverage_start_date, coverage_end_date, approved_by, approved_at) "
            "VALUES (:w, :d, 'POL-1', 'Example Mutual', :s, :e, :u, now())"
        ),
        {"w": ws, "d": document, "s": start, "e": end, "u": user},
    )


def insert_certificate(
    conn: Connection,
    ws: uuid.UUID,
    document: uuid.UUID,
    user: uuid.UUID,
    *,
    issued: date = date(2025, 12, 13),
    expires: date = date(2026, 12, 12),
) -> None:
    conn.execute(
        text(
            "INSERT INTO compliance_records (workspace_id, source_document_id, record_type, "
            "reference_number, issued_at, expires_at, approved_by, approved_at) "
            "VALUES (:w, :d, 'Fire safety', 'FS-1', :i, :x, :u, now())"
        ),
        {"w": ws, "d": document, "i": issued, "x": expires, "u": user},
    )


def test_lease_dates_must_be_in_order(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    same_day = make_document(connection, ws, user)
    backwards = make_document(connection, ws, user)

    insert_lease(connection, ws, same_day, user, start=date(2026, 1, 1), end=date(2026, 1, 1))
    with pytest.raises(IntegrityError), connection.begin_nested():
        insert_lease(connection, ws, backwards, user, start=date(2026, 6, 1), end=date(2026, 5, 31))


def test_lease_rent_must_be_positive(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    zero = make_document(connection, ws, user)
    negative = make_document(connection, ws, user)

    with pytest.raises(IntegrityError), connection.begin_nested():
        insert_lease(connection, ws, zero, user, rent=Decimal("0.00"))
    with pytest.raises(IntegrityError), connection.begin_nested():
        insert_lease(connection, ws, negative, user, rent=Decimal("-5.00"))


def test_lease_currency_must_be_three_capital_letters(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    good = make_document(connection, ws, user)
    lower_case = make_document(connection, ws, user)
    too_short = make_document(connection, ws, user)

    insert_lease(connection, ws, good, user, currency="GBP")
    with pytest.raises(IntegrityError), connection.begin_nested():
        insert_lease(connection, ws, lower_case, user, currency="inr")
    with pytest.raises(IntegrityError), connection.begin_nested():
        insert_lease(connection, ws, too_short, user, currency="IN")


def test_lease_notice_period_must_be_between_0_and_3650_days(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    zero = make_document(connection, ws, user)
    negative = make_document(connection, ws, user)
    huge = make_document(connection, ws, user)

    insert_lease(connection, ws, zero, user, notice=0)
    with pytest.raises(IntegrityError), connection.begin_nested():
        insert_lease(connection, ws, negative, user, notice=-1)
    with pytest.raises(IntegrityError), connection.begin_nested():
        insert_lease(connection, ws, huge, user, notice=4000)


def test_a_document_can_have_only_one_record(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    document = make_document(connection, ws, user)

    insert_lease(connection, ws, document, user)
    with pytest.raises(IntegrityError), connection.begin_nested():
        insert_lease(connection, ws, document, user)  # a valid lease, but the document is taken


def test_a_record_may_have_no_property_but_not_a_property_from_another_workspace(
    connection: Connection,
) -> None:
    ws_a = make_workspace(connection, "ws-a")
    ws_b = make_workspace(connection, "ws-b")
    user = make_user(connection)
    property_in_a = make_property(connection, ws_a)
    document_in_a = make_document(connection, ws_a, user)
    document_in_b = make_document(connection, ws_b, user)

    insert_lease(connection, ws_a, document_in_a, user, property_id=None)  # fine
    with pytest.raises(IntegrityError), connection.begin_nested():
        insert_lease(connection, ws_b, document_in_b, user, property_id=property_in_a)


def test_a_record_cannot_point_at_another_workspaces_document(connection: Connection) -> None:
    ws_a = make_workspace(connection, "ws-a")
    ws_b = make_workspace(connection, "ws-b")
    user = make_user(connection)
    document_in_a = make_document(connection, ws_a, user)

    with pytest.raises(IntegrityError), connection.begin_nested():
        insert_lease(connection, ws_b, document_in_a, user)


def test_insurance_dates_must_be_in_order(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    good = make_document(connection, ws, user)
    backwards = make_document(connection, ws, user)

    insert_policy(connection, ws, good, user)
    with pytest.raises(IntegrityError), connection.begin_nested():
        insert_policy(connection, ws, backwards, user, start=date(2027, 1, 1), end=date(2026, 1, 1))


def test_certificate_dates_must_be_in_order(connection: Connection) -> None:
    ws = make_workspace(connection, "ws-a")
    user = make_user(connection)
    good = make_document(connection, ws, user)
    backwards = make_document(connection, ws, user)

    insert_certificate(connection, ws, good, user)
    with pytest.raises(IntegrityError), connection.begin_nested():
        insert_certificate(
            connection, ws, backwards, user, issued=date(2026, 1, 1), expires=date(2025, 1, 1)
        )