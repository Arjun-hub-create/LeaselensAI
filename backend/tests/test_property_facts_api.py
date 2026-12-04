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

TODAY = date(2026, 11, 16)
VIEWER_A = "a-viewer@example.com"
MANAGER_A = "a-manager@example.com"
MANAGER_B = "b-manager@example.com"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pretend today is a fixed date, so these tests give the same answer on any day."""
    monkeypatch.setattr("app.api.v1.property_facts.today", lambda: TODAY)


@dataclass
class World:
    ws_a: Workspace
    ws_b: Workspace
    manager_a: User
    manager_b: User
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
    manager_a = make_user(MANAGER_A, ws_a, "property_manager")
    manager_b = make_user(MANAGER_B, ws_b, "property_manager")
    return World(
        ws_a=ws_a,
        ws_b=ws_b,
        manager_a=manager_a,
        manager_b=manager_b,
        prop_a=add_property(db_session, ws_a, "P-1"),
        prop_a2=add_property(db_session, ws_a, "P-2"),
        prop_b=add_property(db_session, ws_b, "P-9"),
    )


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


def add_lease(
    db: Session,
    workspace: Workspace,
    user: User,
    property_id: uuid.UUID | None,
    end: date,
    reference: str = "L-1",
) -> Lease:
    document = make_document(db, workspace, user)
    lease = Lease(
        workspace_id=workspace.id,
        property_id=property_id,
        source_document_id=document.id,
        lease_reference=reference,
        start_date=date(2020, 1, 1),
        end_date=end,
        notice_period_days=60,
        rent_amount=Decimal("42000.00"),
        currency_code="INR",
        approved_by=user.id,
        approved_at=datetime.now(UTC),
    )
    db.add(lease)
    db.flush()
    return lease


def add_policy(
    db: Session,
    workspace: Workspace,
    user: User,
    property_id: uuid.UUID | None,
    end: date,
    number: str = "POL-1",
) -> InsurancePolicy:
    document = make_document(db, workspace, user)
    policy = InsurancePolicy(
        workspace_id=workspace.id,
        property_id=property_id,
        source_document_id=document.id,
        policy_number=number,
        provider_name="Example Mutual",
        coverage_start_date=date(2020, 1, 1),
        coverage_end_date=end,
        coverage_summary="Buildings and contents",
        approved_by=user.id,
        approved_at=datetime.now(UTC),
    )
    db.add(policy)
    db.flush()
    return policy


def add_certificate(
    db: Session,
    workspace: Workspace,
    user: User,
    property_id: uuid.UUID | None,
    expires: date,
    reference: str = "FS-1",
) -> ComplianceRecord:
    document = make_document(db, workspace, user)
    record = ComplianceRecord(
        workspace_id=workspace.id,
        property_id=property_id,
        source_document_id=document.id,
        record_type="Fire safety certificate",
        reference_number=reference,
        issued_at=date(2020, 1, 1),
        expires_at=expires,
        approved_by=user.id,
        approved_at=datetime.now(UTC),
    )
    db.add(record)
    db.flush()
    return record


def url(prop: Property) -> str:
    return f"/api/v1/properties/{prop.id}/facts"


def test_reading_requires_login(client: TestClient) -> None:
    assert client.get(f"/api/v1/properties/{uuid.uuid4()}/facts").status_code == 401


def test_all_three_kinds_are_listed_with_their_details_and_days_remaining(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    lease = add_lease(
        db_session, world.ws_a, world.manager_a, world.prop_a.id, TODAY + timedelta(days=30), "L-30"
    )
    policy = add_policy(
        db_session, world.ws_a, world.manager_a, world.prop_a.id, TODAY + timedelta(days=10), "POL-10"
    )
    record = add_certificate(
        db_session, world.ws_a, world.manager_a, world.prop_a.id, TODAY + timedelta(days=200), "FS-200"
    )

    response = login(VIEWER_A).get(url(world.prop_a))  # a viewer may read

    body = response.json()
    assert response.status_code == 200
    assert body["as_of"] == "2026-11-16"

    (lease_out,) = body["leases"]
    assert lease_out["id"] == str(lease.id)
    assert lease_out["source_document_id"] == str(lease.source_document_id)
    assert lease_out["lease_reference"] == "L-30"
    assert Decimal(lease_out["rent_amount"]) == Decimal("42000.00")
    assert lease_out["currency_code"] == "INR"
    assert lease_out["notice_period_days"] == 60
    assert lease_out["days_remaining"] == 30
    assert lease_out["approved_by_name"] == world.manager_a.display_name

    (policy_out,) = body["insurance_policies"]
    assert policy_out["id"] == str(policy.id)
    assert policy_out["policy_number"] == "POL-10"
    assert policy_out["provider_name"] == "Example Mutual"
    assert policy_out["coverage_summary"] == "Buildings and contents"
    assert policy_out["days_remaining"] == 10

    (record_out,) = body["compliance_records"]
    assert record_out["id"] == str(record.id)
    assert record_out["record_type"] == "Fire safety certificate"
    assert record_out["reference_number"] == "FS-200"
    assert record_out["days_remaining"] == 200


def test_a_record_that_has_ended_has_negative_days_and_today_is_zero(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_policy(db_session, world.ws_a, world.manager_a, world.prop_a.id, TODAY - timedelta(days=10), "OLD")
    add_policy(db_session, world.ws_a, world.manager_a, world.prop_a.id, TODAY, "TODAY")

    items = login(VIEWER_A).get(url(world.prop_a)).json()["insurance_policies"]

    assert {item["policy_number"]: item["days_remaining"] for item in items} == {
        "OLD": -10,
        "TODAY": 0,
    }


def test_the_latest_ending_record_comes_first(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_policy(db_session, world.ws_a, world.manager_a, world.prop_a.id, TODAY + timedelta(days=5), "SOON")
    add_policy(db_session, world.ws_a, world.manager_a, world.prop_a.id, TODAY + timedelta(days=90), "LATE")
    add_policy(db_session, world.ws_a, world.manager_a, world.prop_a.id, TODAY - timedelta(days=20), "OLD")

    items = login(VIEWER_A).get(url(world.prop_a)).json()["insurance_policies"]

    assert [item["policy_number"] for item in items] == ["LATE", "SOON", "OLD"]


def test_only_this_propertys_records_are_listed(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    end = TODAY + timedelta(days=30)
    add_policy(db_session, world.ws_a, world.manager_a, world.prop_a.id, end, "MINE")
    add_policy(db_session, world.ws_a, world.manager_a, world.prop_a2.id, end, "SIBLING")
    add_policy(db_session, world.ws_a, world.manager_a, None, end, "NO-PROPERTY")
    add_policy(db_session, world.ws_b, world.manager_b, world.prop_b.id, end, "FOREIGN")

    items = login(VIEWER_A).get(url(world.prop_a)).json()["insurance_policies"]

    assert [item["policy_number"] for item in items] == ["MINE"]


def test_a_property_without_approved_records_has_empty_lists(
    world: World, login: Callable[[str], TestClient]
) -> None:
    body = login(VIEWER_A).get(url(world.prop_a)).json()

    assert body["leases"] == []
    assert body["insurance_policies"] == []
    assert body["compliance_records"] == []


def test_another_workspaces_property_is_not_found(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    add_policy(db_session, world.ws_b, world.manager_b, world.prop_b.id, TODAY, "FOREIGN")

    assert login(VIEWER_A).get(url(world.prop_b)).status_code == 404
    assert login(MANAGER_B).get(url(world.prop_b)).status_code == 200


def test_an_unknown_property_is_not_found_and_a_bad_id_is_refused(
    world: World, login: Callable[[str], TestClient]
) -> None:
    viewer = login(VIEWER_A)

    assert viewer.get(f"/api/v1/properties/{uuid.uuid4()}/facts").status_code == 404
    assert viewer.get("/api/v1/properties/not-a-uuid/facts").status_code == 422