import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Property, PropertyLedgerEntry, User, Workspace

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

ADMIN_A = "a-admin@example.com"
MANAGER_A = "a-manager@example.com"
REVIEWER_A = "a-reviewer@example.com"
VIEWER_A = "a-viewer@example.com"
MANAGER_B = "b-manager@example.com"
BASE_TIME = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)
VALID: dict[str, Any] = {"entry_type": "charge", "amount": "1000.00", "currency_code": "INR"}


@dataclass
class World:
    ws_a: Workspace
    ws_b: Workspace
    prop_a: Property
    prop_a2: Property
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
    make_user(MANAGER_A, ws_a, "property_manager")
    make_user(REVIEWER_A, ws_a, "reviewer")
    make_user(VIEWER_A, ws_a, "viewer")
    make_user(MANAGER_B, ws_b, "property_manager")
    return World(
        ws_a=ws_a,
        ws_b=ws_b,
        prop_a=add_property(db_session, ws_a, "P-1"),
        prop_a2=add_property(db_session, ws_a, "P-2"),
        prop_b=add_property(db_session, ws_b, "P-9"),
    )


def add_entry(
    db: Session,
    prop: Property,
    entry_type: str,
    amount: str,
    *,
    direction: str | None = None,
    currency: str = "INR",
    posted_at: datetime | None = None,
    reference: str | None = None,
) -> PropertyLedgerEntry:
    values: dict[str, Any] = {
        "workspace_id": prop.workspace_id,
        "property_id": prop.id,
        "entry_type": entry_type,
        "direction": direction,
        "amount": Decimal(amount),
        "currency_code": currency,
        "reference": reference,
    }
    if posted_at is not None:
        values["posted_at"] = posted_at  # without this the database stamps the entry itself
    entry = PropertyLedgerEntry(**values)
    db.add(entry)
    db.flush()
    return entry


def csrf(test_client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": test_client.cookies.get(settings.csrf_cookie_name) or ""}


def url(prop: Property, suffix: str = "") -> str:
    return f"/api/v1/properties/{prop.id}/ledger{suffix}"


def post_entry(test_client: TestClient, prop: Property, body: dict[str, Any]) -> Response:
    return test_client.post(url(prop), json=body, headers=csrf(test_client))


def count_entries(db: Session, prop: Property) -> int:
    return db.execute(
        select(func.count())
        .select_from(PropertyLedgerEntry)
        .where(PropertyLedgerEntry.property_id == prop.id)
    ).scalar_one()


def balances(test_client: TestClient, prop: Property) -> list[dict[str, str]]:
    response = test_client.get(url(prop, "/balance"))
    assert response.status_code == 200
    return response.json()["balances"]


def test_everything_requires_login(client: TestClient) -> None:
    some = uuid.uuid4()
    assert client.get(f"/api/v1/properties/{some}/ledger").status_code == 401
    assert client.get(f"/api/v1/properties/{some}/ledger/balance").status_code == 401
    assert client.post(f"/api/v1/properties/{some}/ledger", json=VALID).status_code == 401


@pytest.mark.parametrize("email", [ADMIN_A, MANAGER_A, REVIEWER_A, VIEWER_A])
def test_every_role_can_read_the_ledger_and_the_balance(
    world: World, login: Callable[[str], TestClient], db_session: Session, email: str
) -> None:
    add_entry(db_session, world.prop_a, "charge", "100.00")
    member = login(email)

    listing = member.get(url(world.prop_a))

    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert len(balances(member, world.prop_a)) == 1


@pytest.mark.parametrize(("email", "allowed"), [(ADMIN_A, True), (MANAGER_A, True), (REVIEWER_A, False), (VIEWER_A, False)])
def test_only_admins_and_managers_can_add_entries(
    world: World, login: Callable[[str], TestClient], db_session: Session, email: str, allowed: bool
) -> None:
    response = post_entry(login(email), world.prop_a, VALID)

    assert response.status_code == (201 if allowed else 403)
    assert count_entries(db_session, world.prop_a) == (1 if allowed else 0)


def test_adding_an_entry_needs_the_csrf_header(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    response = login(MANAGER_A).post(url(world.prop_a), json=VALID)

    assert response.status_code == 403
    assert count_entries(db_session, world.prop_a) == 0


def test_a_new_entry_is_saved_in_the_callers_workspace_with_exact_money(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    body = {
        "entry_type": "charge",
        "amount": "42000.50",
        "currency_code": "inr",
        "due_date": "2026-12-01",
        "reference": "RENT-DEC",
        "description": "Monthly rent for December",
    }

    response = post_entry(login(MANAGER_A), world.prop_a, body)

    assert response.status_code == 201
    out = response.json()
    assert out["entry_type"] == "charge"
    assert out["direction"] is None
    assert Decimal(out["amount"]) == Decimal("42000.50")
    assert out["currency_code"] == "INR"  # upper-cased
    assert out["due_date"] == "2026-12-01"
    assert out["reference"] == "RENT-DEC"
    assert out["property_id"] == str(world.prop_a.id)
    assert out["is_demo"] is False
    saved = db_session.get(PropertyLedgerEntry, uuid.UUID(out["id"]))
    assert saved is not None
    assert saved.workspace_id == world.ws_a.id
    assert saved.amount == Decimal("42000.50")
    assert saved.posted_at is not None  # stamped by the server, not chosen by the client


def test_an_adjustment_is_saved_with_its_direction(
    world: World, login: Callable[[str], TestClient]
) -> None:
    body = {"entry_type": "adjustment", "direction": "decrease", "amount": "5.00", "currency_code": "INR"}

    response = post_entry(login(MANAGER_A), world.prop_a, body)

    assert response.status_code == 201
    assert response.json()["direction"] == "decrease"


@pytest.mark.parametrize(
    "body",
    [
        {**VALID, "amount": "0.00"},
        {**VALID, "amount": "-5.00"},
        {**VALID, "amount": "10.005"},
        {**VALID, "amount": "1000000000000.00"},
        {**VALID, "amount": "abc"},
        {"entry_type": "charge", "currency_code": "INR"},
        {**VALID, "entry_type": "refund"},
        {**VALID, "entry_type": "adjustment"},
        {**VALID, "direction": "increase"},
        {"entry_type": "adjustment", "direction": "sideways", "amount": "1.00", "currency_code": "INR"},
        {**VALID, "currency_code": "RUPEES"},
        {**VALID, "currency_code": "IN"},
        {**VALID, "due_date": "not-a-date"},
        {**VALID, "reference": ""},
        {**VALID, "reference": "x" * 81},
        {**VALID, "workspace_id": str(uuid.uuid4())},
        {**VALID, "property_id": str(uuid.uuid4())},
        {**VALID, "posted_at": "2020-01-01T00:00:00Z"},
    ],
)
def test_malformed_entries_are_refused_and_nothing_is_saved(
    world: World, login: Callable[[str], TestClient], db_session: Session, body: dict[str, Any]
) -> None:
    response = post_entry(login(MANAGER_A), world.prop_a, body)

    assert response.status_code == 422
    assert count_entries(db_session, world.prop_a) == 0


def test_another_workspaces_property_is_not_found_for_every_route(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_entry(db_session, world.prop_b, "charge", "100.00")
    manager = login(MANAGER_A)

    assert manager.get(url(world.prop_b)).status_code == 404
    assert manager.get(url(world.prop_b, "/balance")).status_code == 404
    assert post_entry(manager, world.prop_b, VALID).status_code == 404
    assert count_entries(db_session, world.prop_b) == 1  # still only the one that was already there


def test_an_unknown_property_is_not_found_and_a_bad_id_is_refused(
    world: World, login: Callable[[str], TestClient]
) -> None:
    manager = login(MANAGER_A)

    assert manager.get(f"/api/v1/properties/{uuid.uuid4()}/ledger").status_code == 404
    assert manager.get("/api/v1/properties/not-a-uuid/ledger").status_code == 422


def test_entries_are_listed_newest_first_with_paging(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_entry(db_session, world.prop_a, "charge", "1.00", posted_at=BASE_TIME, reference="old")
    add_entry(
        db_session, world.prop_a, "charge", "2.00", posted_at=BASE_TIME + timedelta(days=1), reference="mid"
    )
    add_entry(
        db_session, world.prop_a, "charge", "3.00", posted_at=BASE_TIME + timedelta(days=2), reference="new"
    )
    viewer = login(VIEWER_A)

    first = viewer.get(url(world.prop_a), params={"limit": 2}).json()
    second = viewer.get(url(world.prop_a), params={"limit": 2, "offset": 2}).json()

    assert first["total"] == 3
    assert [item["reference"] for item in first["items"]] == ["new", "mid"]
    assert [item["reference"] for item in second["items"]] == ["old"]


def test_the_list_can_be_filtered_by_entry_type(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_entry(db_session, world.prop_a, "charge", "100.00")
    add_entry(db_session, world.prop_a, "payment", "40.00")
    viewer = login(VIEWER_A)

    payments = viewer.get(url(world.prop_a), params={"entry_type": "payment"}).json()

    assert payments["total"] == 1
    assert payments["items"][0]["entry_type"] == "payment"
    assert viewer.get(url(world.prop_a), params={"entry_type": "refund"}).status_code == 422


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}])
def test_paging_limits_are_enforced(
    world: World, login: Callable[[str], TestClient], params: dict[str, int]
) -> None:
    assert login(VIEWER_A).get(url(world.prop_a), params=params).status_code == 422


def test_only_this_propertys_entries_are_listed(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_entry(db_session, world.prop_a, "charge", "1.00", reference="mine")
    add_entry(db_session, world.prop_a2, "charge", "2.00", reference="sibling")  # same workspace
    add_entry(db_session, world.prop_b, "charge", "3.00", reference="foreign")  # another workspace

    body = login(VIEWER_A).get(url(world.prop_a)).json()

    assert [item["reference"] for item in body["items"]] == ["mine"]


def test_the_balance_combines_every_kind_of_entry(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_entry(db_session, world.prop_a, "charge", "100.00")
    add_entry(db_session, world.prop_a, "payment", "40.00")
    add_entry(db_session, world.prop_a, "adjustment", "5.00", direction="increase")
    add_entry(db_session, world.prop_a, "adjustment", "2.00", direction="decrease")

    (balance,) = balances(login(VIEWER_A), world.prop_a)

    assert balance["currency_code"] == "INR"
    assert Decimal(balance["charges"]) == Decimal("100.00")
    assert Decimal(balance["payments"]) == Decimal("40.00")
    assert Decimal(balance["adjustments_increase"]) == Decimal("5.00")
    assert Decimal(balance["adjustments_decrease"]) == Decimal("2.00")
    assert Decimal(balance["balance_owed"]) == Decimal("63.00")


def test_balances_are_kept_apart_by_currency(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_entry(db_session, world.prop_a, "charge", "100.00", currency="INR")
    add_entry(db_session, world.prop_a, "charge", "50.00", currency="USD")
    add_entry(db_session, world.prop_a, "payment", "20.00", currency="USD")

    found = {b["currency_code"]: Decimal(b["balance_owed"]) for b in balances(login(VIEWER_A), world.prop_a)}

    assert found == {"INR": Decimal("100.00"), "USD": Decimal("30.00")}


def test_a_property_without_entries_has_no_balances(
    world: World, login: Callable[[str], TestClient]
) -> None:
    assert balances(login(VIEWER_A), world.prop_a) == []


def test_the_balance_ignores_other_properties_and_workspaces(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_entry(db_session, world.prop_a, "charge", "10.00")
    add_entry(db_session, world.prop_a2, "charge", "700.00")
    add_entry(db_session, world.prop_b, "charge", "9000.00")

    (balance,) = balances(login(VIEWER_A), world.prop_a)

    assert Decimal(balance["balance_owed"]) == Decimal("10.00")


def test_a_balance_below_zero_means_credit(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_entry(db_session, world.prop_a, "charge", "10.00")
    add_entry(db_session, world.prop_a, "payment", "25.00")

    (balance,) = balances(login(VIEWER_A), world.prop_a)

    assert Decimal(balance["balance_owed"]) == Decimal("-15.00")


def test_entries_added_through_the_api_show_up_in_the_balance(
    world: World, login: Callable[[str], TestClient]
) -> None:
    manager = login(MANAGER_A)
    assert post_entry(manager, world.prop_a, {**VALID, "amount": "1000.00"}).status_code == 201
    payment = {"entry_type": "payment", "amount": "250.00", "currency_code": "INR"}
    assert post_entry(manager, world.prop_a, payment).status_code == 201

    (balance,) = balances(login(VIEWER_A), world.prop_a)

    assert Decimal(balance["balance_owed"]) == Decimal("750.00")