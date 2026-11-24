import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    ComplianceRecord,
    Document,
    ExtractedField,
    ExtractionRun,
    InsurancePolicy,
    Lease,
    Property,
    User,
    Workspace,
)

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

DOCS = "/api/v1/documents"
REVIEWER_A = "a-reviewer@example.com"

Rows = list[tuple[str, str | None, str | None]]  # key, raw value, normalised value

LEASE_ROWS: Rows = [
    ("lease_reference", "LS-GW-2026-014", "LS-GW-2026-014"),
    ("start_date", "19 December 2025", "2025-12-19"),
    ("end_date", "18 December 2026", "2026-12-18"),
    ("rent_amount", "INR 42,000.00", "INR 42000.00"),
    ("notice_period_days", "60 days", "60"),
]
INSURANCE_ROWS: Rows = [
    ("policy_number", "POL-2027-0042", "POL-2027-0042"),
    ("provider_name", "Example Mutual Insurance", "Example Mutual Insurance"),
    ("coverage_start_date", "1 July 2026", "2026-07-01"),
    ("coverage_end_date", "30 June 2027", "2027-06-30"),
    ("coverage_summary", "Buildings and contents", "Buildings and contents"),
]
CERTIFICATE_ROWS: Rows = [
    ("record_type", "Fire safety certificate", "Fire safety certificate"),
    ("reference_number", "FS-2026-0887", "FS-2026-0887"),
    ("issued_at", "13 December 2025", "2025-12-13"),
    ("expires_at", "12 December 2026", "2026-12-12"),
]


@dataclass
class World:
    ws_a: Workspace
    manager: User
    reviewer: User


@pytest.fixture
def world(
    make_workspace: Callable[[str], Workspace],
    make_user: Callable[[str, Workspace, str], User],
) -> World:
    ws_a = make_workspace("ws-a")
    manager = make_user("a-manager@example.com", ws_a, "property_manager")
    reviewer = make_user(REVIEWER_A, ws_a, "reviewer")
    return World(ws_a=ws_a, manager=manager, reviewer=reviewer)


def csrf(test_client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": test_client.cookies.get(settings.csrf_cookie_name) or ""}


def add_property(db: Session, world: World) -> Property:
    prop = Property(
        workspace_id=world.ws_a.id,
        property_code="P-1",
        name="Sample",
        property_type="residential",
        city="Pune",
        country_code="IN",
    )
    db.add(prop)
    db.flush()
    return prop


def seed(
    db: Session,
    world: World,
    document_type: str,
    rows: Rows,
    property_id: uuid.UUID | None = None,
) -> tuple[Document, dict[str, ExtractedField]]:
    token = uuid.uuid4().hex
    document = Document(
        workspace_id=world.ws_a.id,
        property_id=property_id,
        uploaded_by=world.manager.id,
        original_filename="sample.pdf",
        mime_type="application/pdf",
        file_size_bytes=10,
        sha256=token * 2,
        storage_key=f"key-{token}",
        status="needs_review",
        document_type=document_type,
    )
    db.add(document)
    db.flush()
    run = ExtractionRun(
        workspace_id=world.ws_a.id,
        document_id=document.id,
        model_name="test-model",
        prompt_version="test-v1",
        status="succeeded",
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
    )
    db.add(run)
    db.flush()
    fields: dict[str, ExtractedField] = {}
    for key, raw, normalised in rows:
        field = ExtractedField(
            workspace_id=world.ws_a.id,
            document_id=document.id,
            extraction_run_id=run.id,
            field_key=key,
            value_json={"raw": raw},
            normalised_value=normalised,
            page_number=1,
            evidence_quote="a quote from the page",
            problems=[],
        )
        db.add(field)
        fields[key] = field
    db.flush()
    return document, fields


def decide_in_db(
    db: Session, world: World, fields: dict[str, ExtractedField], keys: list[str], status: str
) -> None:
    for key in keys:
        fields[key].review_status = status
        fields[key].reviewed_by = world.reviewer.id
        fields[key].reviewed_at = datetime.now(UTC)
    db.flush()


def approve(test_client: TestClient, document: Document):
    return test_client.post(f"{DOCS}/{document.id}/approve", headers=csrf(test_client))


def count_records(db: Session, world: World) -> int:
    total = 0
    for model in (Lease, InsurancePolicy, ComplianceRecord):
        total += db.execute(
            select(func.count()).select_from(model).where(model.workspace_id == world.ws_a.id)
        ).scalar_one()
    return total


def test_approving_a_lease_creates_one_lease_from_the_approved_values(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    prop = add_property(db_session, world)
    document, fields = seed(db_session, world, "lease", LEASE_ROWS, property_id=prop.id)
    decide_in_db(db_session, world, fields, list(fields), "approved")

    response = approve(login(REVIEWER_A), document)

    assert response.status_code == 200
    lease = db_session.execute(
        select(Lease).where(Lease.source_document_id == document.id)
    ).scalar_one()
    assert lease.workspace_id == world.ws_a.id
    assert lease.property_id == prop.id
    assert lease.lease_reference == "LS-GW-2026-014"
    assert lease.start_date == date(2025, 12, 19)
    assert lease.end_date == date(2026, 12, 18)
    assert lease.rent_amount == Decimal("42000.00")
    assert lease.currency_code == "INR"
    assert lease.notice_period_days == 60
    assert lease.approved_by == world.reviewer.id
    assert count_records(db_session, world) == 1


def test_approving_insurance_creates_an_insurance_record(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, fields = seed(db_session, world, "insurance_policy", INSURANCE_ROWS)
    decide_in_db(db_session, world, fields, list(fields), "approved")

    approve(login(REVIEWER_A), document)

    policy = db_session.execute(
        select(InsurancePolicy).where(InsurancePolicy.source_document_id == document.id)
    ).scalar_one()
    assert policy.policy_number == "POL-2027-0042"
    assert policy.provider_name == "Example Mutual Insurance"
    assert policy.coverage_end_date == date(2027, 6, 30)
    assert policy.coverage_summary == "Buildings and contents"
    assert policy.property_id is None  # no property was chosen for this document


def test_approving_a_certificate_creates_a_compliance_record(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, fields = seed(db_session, world, "compliance_certificate", CERTIFICATE_ROWS)
    decide_in_db(db_session, world, fields, list(fields), "approved")

    approve(login(REVIEWER_A), document)

    record = db_session.execute(
        select(ComplianceRecord).where(ComplianceRecord.source_document_id == document.id)
    ).scalar_one()
    assert record.record_type == "Fire safety certificate"
    assert record.expires_at == date(2026, 12, 12)


@pytest.mark.parametrize("status", ["pending", "rejected"])
def test_an_optional_value_that_was_not_approved_never_reaches_the_record(
    world: World, login: Callable[[str], TestClient], db_session: Session, status: str
) -> None:
    document, fields = seed(db_session, world, "insurance_policy", INSURANCE_ROWS)
    required = [key for key in fields if key != "coverage_summary"]
    decide_in_db(db_session, world, fields, required, "approved")
    if status == "rejected":
        decide_in_db(db_session, world, fields, ["coverage_summary"], "rejected")

    response = approve(login(REVIEWER_A), document)

    assert response.status_code == 200
    policy = db_session.execute(
        select(InsurancePolicy).where(InsurancePolicy.source_document_id == document.id)
    ).scalar_one()
    assert policy.coverage_summary is None


def test_a_corrected_value_is_what_reaches_the_record(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, fields = seed(db_session, world, "insurance_policy", INSURANCE_ROWS)
    others = [key for key in fields if key != "coverage_end_date"]
    decide_in_db(db_session, world, fields, others, "approved")
    reviewer = login(REVIEWER_A)

    corrected = reviewer.patch(
        f"{DOCS}/{document.id}/fields/{fields['coverage_end_date'].id}",
        json={"action": "correct", "value": "31 December 2027"},
        headers=csrf(reviewer),
    )
    assert corrected.status_code == 200
    assert approve(reviewer, document).status_code == 200

    policy = db_session.execute(
        select(InsurancePolicy).where(InsurancePolicy.source_document_id == document.id)
    ).scalar_one()
    assert policy.coverage_end_date == date(2027, 12, 31)  # not the 30 June the model found


def test_dates_in_the_wrong_order_refuse_approval_and_change_nothing(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    backwards: Rows = [
        row if row[0] != "end_date" else ("end_date", "1 January 2025", "2025-01-01")
        for row in LEASE_ROWS
    ]
    document, fields = seed(db_session, world, "lease", backwards)
    decide_in_db(db_session, world, fields, list(fields), "approved")

    response = approve(login(REVIEWER_A), document)

    assert response.status_code == 422
    assert "before" in response.json()["detail"]
    db_session.refresh(document)
    assert document.status == "needs_review"  # still waiting for a person
    assert document.reviewed_by is None
    assert count_records(db_session, world) == 0


def test_a_text_value_that_is_too_long_refuses_approval(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    long_reference: Rows = [
        row if row[0] != "lease_reference" else ("lease_reference", "X" * 130, "X" * 130)
        for row in LEASE_ROWS
    ]
    document, fields = seed(db_session, world, "lease", long_reference)
    decide_in_db(db_session, world, fields, list(fields), "approved")

    response = approve(login(REVIEWER_A), document)

    assert response.status_code == 422
    assert "too long" in response.json()["detail"]
    assert count_records(db_session, world) == 0


@pytest.mark.parametrize("document_type", ["other", "unknown", "inspection_report"])
def test_types_without_a_record_table_can_be_approved_without_creating_a_record(
    world: World, login: Callable[[str], TestClient], db_session: Session, document_type: str
) -> None:
    document, _ = seed(db_session, world, document_type, [])

    response = approve(login(REVIEWER_A), document)

    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    assert count_records(db_session, world) == 0


def test_approving_twice_creates_only_one_record(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, fields = seed(db_session, world, "lease", LEASE_ROWS)
    decide_in_db(db_session, world, fields, list(fields), "approved")
    reviewer = login(REVIEWER_A)

    assert approve(reviewer, document).status_code == 200
    assert approve(reviewer, document).status_code == 409
    assert count_records(db_session, world) == 1