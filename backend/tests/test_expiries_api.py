import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    ComplianceRecord,
    Document,
    InsurancePolicy,
    Lease,
    Property,
    User,
    Workspace,
)

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

URL = "/api/v1/expiries"
TODAY = date(2026, 11, 16)
VIEWER_A = "a-viewer@example.com"
MANAGER_A = "a-manager@example.com"
MANAGER_B = "b-manager@example.com"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pretend today is a fixed date, so these tests give the same answer on any day."""
    monkeypatch.setattr("app.api.v1.expiries.today", lambda: TODAY)


@dataclass
class World:
    ws_a: Workspace
    ws_b: Workspace
    manager_a: User
    manager_b: User


@pytest.fixture
def world(
    make_workspace: Callable[[str], Workspace],
    make_user: Callable[[str, Workspace, str], User],
) -> World:
    ws_a = make_workspace("ws-a")
    ws_b = make_workspace("ws-b")
    make_user(VIEWER_A, ws_a, "viewer")
    manager_a = make_user(MANAGER_A, ws_a, "property_manager")
    manager_b = make_user(MANAGER_B, ws_b, "property_manager")
    return World(ws_a=ws_a, ws_b=ws_b, manager_a=manager_a, manager_b=manager_b)


def make_document(db: Session, workspace: Workspace, user: User) -> Document:
    token = uuid.uuid4().hex
    document = Document(
        workspace_id=workspace.id,
        uploaded_by=user.id,
        original_filename="f.pdf",
        mime_type="application/pdf",
        file_size_bytes=10,
        sha256=token * 2,
        storage_key=f"key-{token}",
        status="approved",
        document_type="other",
    )
    db.add(document)
    db.flush()
    return document


def add_property(db: Session, workspace: Workspace, name: str = "Greenwood Residency") -> Property:
    prop = Property(
        workspace_id=workspace.id,
        property_code=f"P-{uuid.uuid4().hex[:6]}",
        name=name,
        property_type="residential",
        city="Pune",
        country_code="IN",
    )
    db.add(prop)
    db.flush()
    return prop


def add_lease(
    db: Session,
    workspace: Workspace,
    user: User,
    end: date,
    property_id: uuid.UUID | None = None,
    reference: str = "L-1",
) -> None:
    document = make_document(db, workspace, user)
    db.add(
        Lease(
            workspace_id=workspace.id,
            property_id=property_id,
            source_document_id=document.id,
            lease_reference=reference,
            start_date=date(2020, 1, 1),
            end_date=end,
            rent_amount=Decimal("100.00"),
            currency_code="INR",
            approved_by=user.id,
            approved_at=datetime.now(UTC),
        )
    )
    db.flush()


def add_policy(
    db: Session,
    workspace: Workspace,
    user: User,
    end: date,
    property_id: uuid.UUID | None = None,
    number: str = "POL-1",
) -> None:
    document = make_document(db, workspace, user)
    db.add(
        InsurancePolicy(
            workspace_id=workspace.id,
            property_id=property_id,
            source_document_id=document.id,
            policy_number=number,
            provider_name="Example Mutual",
            coverage_start_date=date(2020, 1, 1),
            coverage_end_date=end,
            approved_by=user.id,
            approved_at=datetime.now(UTC),
        )
    )
    db.flush()


def add_certificate(
    db: Session,
    workspace: Workspace,
    user: User,
    expires: date,
    reference: str = "FS-1",
) -> None:
    document = make_document(db, workspace, user)
    db.add(
        ComplianceRecord(
            workspace_id=workspace.id,
            source_document_id=document.id,
            record_type="Fire safety certificate",
            reference_number=reference,
            issued_at=date(2020, 1, 1),
            expires_at=expires,
            approved_by=user.id,
            approved_at=datetime.now(UTC),
        )
    )
    db.flush()


def references(test_client: TestClient, **params: int) -> list[str]:
    response = test_client.get(URL, params=params)
    assert response.status_code == 200
    return [item["reference"] for item in response.json()["items"]]


def test_listing_requires_login(client: TestClient) -> None:
    assert client.get(URL).status_code == 401


def test_all_three_kinds_are_listed_soonest_first_with_days_remaining(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_lease(db_session, world.ws_a, world.manager_a, TODAY + timedelta(days=30), reference="L-30")
    add_policy(db_session, world.ws_a, world.manager_a, TODAY + timedelta(days=10), number="POL-10")
    add_certificate(db_session, world.ws_a, world.manager_a, TODAY + timedelta(days=20), reference="FS-20")

    response = login(VIEWER_A).get(URL)  # viewers may read

    body = response.json()
    assert response.status_code == 200
    assert body["as_of"] == "2026-11-16"
    assert body["within_days"] == 60
    items = body["items"]
    assert [(i["kind"], i["reference"], i["days_remaining"]) for i in items] == [
        ("insurance_policy", "POL-10", 10),
        ("compliance_certificate", "FS-20", 20),
        ("lease", "L-30", 30),
    ]
    assert [i["title"] for i in items] == ["Insurance policy", "Fire safety certificate", "Lease"]
    assert items[0]["expires_on"] == "2026-11-26"


def test_the_window_includes_today_and_the_last_day_but_not_the_past_or_beyond(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    for number, offset in (("YESTERDAY", -1), ("TODAY", 0), ("DAY-60", 60), ("DAY-61", 61)):
        add_policy(
            db_session, world.ws_a, world.manager_a, TODAY + timedelta(days=offset), number=number
        )

    assert references(login(VIEWER_A)) == ["TODAY", "DAY-60"]


def test_the_window_can_be_widened(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_policy(db_session, world.ws_a, world.manager_a, TODAY + timedelta(days=100), number="LATER")
    viewer = login(VIEWER_A)

    assert references(viewer) == []
    assert references(viewer, within_days=120) == ["LATER"]


def test_only_the_callers_workspace_is_listed(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_policy(db_session, world.ws_b, world.manager_b, TODAY + timedelta(days=5), number="B-POLICY")
    add_policy(db_session, world.ws_a, world.manager_a, TODAY + timedelta(days=6), number="A-POLICY")

    assert references(login(VIEWER_A)) == ["A-POLICY"]
    assert references(login(MANAGER_B)) == ["B-POLICY"]


def test_the_property_name_is_included_when_there_is_one(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    prop = add_property(db_session, world.ws_a, name="Greenwood Residency")
    add_policy(
        db_session, world.ws_a, world.manager_a, TODAY + timedelta(days=5),
        property_id=prop.id, number="WITH-PROPERTY",
    )
    add_policy(
        db_session, world.ws_a, world.manager_a, TODAY + timedelta(days=6), number="NO-PROPERTY"
    )

    items = login(VIEWER_A).get(URL).json()["items"]

    assert [(i["reference"], i["property_name"]) for i in items] == [
        ("WITH-PROPERTY", "Greenwood Residency"),
        ("NO-PROPERTY", None),
    ]
    assert items[0]["property_id"] == str(prop.id)


@pytest.mark.parametrize("within_days", [0, -5, 366])
def test_a_window_outside_1_to_365_days_is_refused(
    world: World, login: Callable[[str], TestClient], within_days: int
) -> None:
    assert login(VIEWER_A).get(URL, params={"within_days": within_days}).status_code == 422


def test_the_longest_window_is_accepted(world: World, login: Callable[[str], TestClient]) -> None:
    assert login(VIEWER_A).get(URL, params={"within_days": 365}).status_code == 200