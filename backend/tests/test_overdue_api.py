import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ledger.overdue import OVERDUE_RULE
from app.models import Property, PropertyLedgerEntry, User, Workspace

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

TODAY = date(2026, 11, 16)
BASE_TIME = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
VIEWER_A = "a-viewer@example.com"
MANAGER_B = "b-manager@example.com"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pretend today is a fixed date, so these tests give the same answer on any day."""
    monkeypatch.setattr("app.api.v1.overdue.today", lambda: TODAY)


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
    due: date | None = None,
    currency: str = "INR",
    posted_at: datetime = BASE_TIME,
) -> PropertyLedgerEntry:
    values: dict[str, Any] = {
        "workspace_id": prop.workspace_id,
        "property_id": prop.id,
        "entry_type": entry_type,
        "amount": Decimal(amount),
        "currency_code": currency,
        "due_date": due,
        "posted_at": posted_at,
    }
    entry = PropertyLedgerEntry(**values)
    db.add(entry)
    db.flush()
    return entry


def url(prop: Property) -> str:
    return f"/api/v1/properties/{prop.id}/ledger/overdue"


def test_reading_requires_login(client: TestClient) -> None:
    assert client.get(f"/api/v1/properties/{uuid.uuid4()}/ledger/overdue").status_code == 401


def test_the_rule_is_applied_and_reported_with_its_wording(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    october = add_entry(db_session, world.prop_a, "charge", "100.00", due=date(2026, 10, 1))
    november = add_entry(
        db_session, world.prop_a, "charge", "100.00", due=date(2026, 11, 1),
        posted_at=BASE_TIME + timedelta(days=1),
    )
    add_entry(
        db_session, world.prop_a, "charge", "100.00", due=date(2026, 11, 20),
        posted_at=BASE_TIME + timedelta(days=2),
    )
    add_entry(db_session, world.prop_a, "payment", "130.00")

    response = login(VIEWER_A).get(url(world.prop_a))  # a viewer may read

    body = response.json()
    assert response.status_code == 200
    assert body["property_id"] == str(world.prop_a.id)
    assert body["as_of"] == "2026-11-16"
    assert body["rule"] == OVERDUE_RULE
    (inr,) = body["currencies"]
    assert inr["currency_code"] == "INR"
    assert Decimal(inr["overdue_amount"]) == Decimal("70.00")
    assert Decimal(inr["not_yet_due_amount"]) == Decimal("100.00")
    assert inr["max_days_overdue"] == 15
    assert inr["oldest_due_date"] == "2026-11-01"
    (item,) = inr["overdue_charges"]
    assert item["charge_id"] == str(november.id)  # October (settled first) is not listed
    assert item["charge_id"] != str(october.id)
    assert item["due_date"] == "2026-11-01"
    assert Decimal(item["original_amount"]) == Decimal("100.00")
    assert Decimal(item["unsettled_amount"]) == Decimal("70.00")
    assert item["days_overdue"] == 15


def test_a_property_with_nothing_overdue_says_so(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_entry(db_session, world.prop_a, "charge", "100.00", due=date(2026, 10, 1))
    add_entry(db_session, world.prop_a, "payment", "100.00")

    (inr,) = login(VIEWER_A).get(url(world.prop_a)).json()["currencies"]

    assert Decimal(inr["overdue_amount"]) == Decimal("0.00")
    assert inr["overdue_charges"] == []
    assert inr["oldest_due_date"] is None
    assert inr["max_days_overdue"] == 0


def test_a_property_without_entries_has_no_currencies(
    world: World, login: Callable[[str], TestClient]
) -> None:
    assert login(VIEWER_A).get(url(world.prop_a)).json()["currencies"] == []


def test_only_this_propertys_entries_count(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_entry(db_session, world.prop_a, "charge", "10.00", due=date(2026, 10, 1))
    add_entry(db_session, world.prop_a2, "charge", "700.00", due=date(2026, 10, 1))  # same workspace
    add_entry(db_session, world.prop_b, "charge", "9000.00", due=date(2026, 10, 1))  # another workspace

    (inr,) = login(VIEWER_A).get(url(world.prop_a)).json()["currencies"]

    assert Decimal(inr["overdue_amount"]) == Decimal("10.00")


def test_currencies_are_reported_separately(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_entry(db_session, world.prop_a, "charge", "100.00", due=date(2026, 10, 1), currency="INR")
    add_entry(db_session, world.prop_a, "charge", "50.00", due=date(2026, 10, 1), currency="USD")
    add_entry(db_session, world.prop_a, "payment", "50.00", currency="USD")

    found = {
        item["currency_code"]: Decimal(item["overdue_amount"])
        for item in login(VIEWER_A).get(url(world.prop_a)).json()["currencies"]
    }

    assert found == {"INR": Decimal("100.00"), "USD": Decimal("0.00")}


def test_another_workspaces_property_is_not_found(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_entry(db_session, world.prop_b, "charge", "100.00", due=date(2026, 10, 1))

    assert login(VIEWER_A).get(url(world.prop_b)).status_code == 404
    assert login(MANAGER_B).get(url(world.prop_b)).status_code == 200


def test_an_unknown_property_is_not_found_and_a_bad_id_is_refused(
    world: World, login: Callable[[str], TestClient]
) -> None:
    viewer = login(VIEWER_A)

    assert viewer.get(f"/api/v1/properties/{uuid.uuid4()}/ledger/overdue").status_code == 404
    assert viewer.get("/api/v1/properties/not-a-uuid/ledger/overdue").status_code == 422