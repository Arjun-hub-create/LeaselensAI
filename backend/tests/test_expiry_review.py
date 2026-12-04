import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    ComplianceRecord,
    Document,
    InsurancePolicy,
    Lease,
    Property,
    User,
    WorkflowRun,
    WorkflowStepRun,
    Workspace,
)
from app.workflows.engine import run_workflow
from app.workflows.expiry_review import EXPIRY_REVIEW, ExpiryReviewParams

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

TODAY = date(2026, 11, 16)


@dataclass
class World:
    ws_a: Workspace
    ws_b: Workspace
    user_a: User
    user_b: User
    prop_a: Property
    prop_a2: Property
    prop_b: Property


def add_property(db: Session, workspace: Workspace, code: str, name: str) -> Property:
    prop = Property(
        workspace_id=workspace.id,
        property_code=code,
        name=name,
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
    return World(
        ws_a=ws_a,
        ws_b=ws_b,
        user_a=make_user("a@example.com", ws_a, "property_manager"),
        user_b=make_user("b@example.com", ws_b, "property_manager"),
        prop_a=add_property(db_session, ws_a, "P-1", "Alpha House"),
        prop_a2=add_property(db_session, ws_a, "P-2", "Beta Court"),
        prop_b=add_property(db_session, ws_b, "P-9", "Foreign House"),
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


def add_policy(
    db: Session, workspace: Workspace, user: User, prop: Property | None, end: date, number: str
) -> InsurancePolicy:
    document = make_document(db, workspace, user)
    policy = InsurancePolicy(
        workspace_id=workspace.id,
        property_id=prop.id if prop else None,
        source_document_id=document.id,
        policy_number=number,
        provider_name="Example Mutual",
        coverage_start_date=date(2020, 1, 1),
        coverage_end_date=end,
        approved_by=user.id,
        approved_at=datetime.now(UTC),
    )
    db.add(policy)
    db.flush()
    return policy


def add_lease(
    db: Session, workspace: Workspace, user: User, prop: Property | None, end: date, reference: str
) -> Lease:
    document = make_document(db, workspace, user)
    lease = Lease(
        workspace_id=workspace.id,
        property_id=prop.id if prop else None,
        source_document_id=document.id,
        lease_reference=reference,
        start_date=date(2020, 1, 1),
        end_date=end,
        rent_amount=Decimal("100.00"),
        currency_code="INR",
        approved_by=user.id,
        approved_at=datetime.now(UTC),
    )
    db.add(lease)
    db.flush()
    return lease


def add_certificate(
    db: Session, workspace: Workspace, user: User, prop: Property | None, expires: date, reference: str
) -> ComplianceRecord:
    document = make_document(db, workspace, user)
    record = ComplianceRecord(
        workspace_id=workspace.id,
        property_id=prop.id if prop else None,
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


def run_review(db: Session, world: World, **settings_: object) -> WorkflowRun:
    return run_workflow(
        db,
        EXPIRY_REVIEW,
        workspace_id=world.ws_a.id,
        user_id=world.user_a.id,
        params=ExpiryReviewParams(**settings_),  # type: ignore[arg-type]
        today=TODAY,
    )


def steps_of(db: Session, run: WorkflowRun) -> list[WorkflowStepRun]:
    return list(
        db.execute(
            select(WorkflowStepRun)
            .where(WorkflowStepRun.run_id == run.id)
            .order_by(WorkflowStepRun.step_order)
        ).scalars()
    )


def test_all_three_kinds_are_found_grouped_by_property_and_ordered_by_date(
    world: World, db_session: Session
) -> None:
    add_lease(db_session, world.ws_a, world.user_a, world.prop_a, TODAY + timedelta(days=30), "L-30")
    add_policy(db_session, world.ws_a, world.user_a, world.prop_a, TODAY + timedelta(days=10), "POL-10")
    add_certificate(db_session, world.ws_a, world.user_a, world.prop_a2, TODAY + timedelta(days=5), "FS-5")

    run = run_review(db_session, world)

    assert run.status == "succeeded"
    result = run.output_summary_json
    assert result["as_of"] == "2026-11-16"
    assert result["within_days"] == 60
    assert result["total"] == 3
    assert result["by_kind"] == {"lease": 1, "insurance_policy": 1, "compliance_certificate": 1}
    assert result["truncated"] is False
    # The group with the soonest record comes first.
    assert [g["property_name"] for g in result["properties"]] == ["Beta Court", "Alpha House"]
    assert [g["count"] for g in result["properties"]] == [1, 2]
    assert result["properties"][1]["soonest_expires_on"] == "2026-11-26"
    alpha = result["properties"][1]["items"]
    assert [(i["reference"], i["days_remaining"]) for i in alpha] == [("POL-10", 10), ("L-30", 30)]
    assert alpha[0]["kind"] == "insurance_policy"
    assert alpha[0]["title"] == "Insurance policy"
    assert alpha[0]["expires_on"] == "2026-11-26"


def test_every_step_is_recorded_with_counts(world: World, db_session: Session) -> None:
    add_policy(db_session, world.ws_a, world.user_a, world.prop_a, TODAY + timedelta(days=10), "POL-10")
    add_lease(db_session, world.ws_a, world.user_a, None, TODAY + timedelta(days=20), "L-NO-PROPERTY")

    run = run_review(db_session, world, within_days=30)

    find, group, prepare = steps_of(db_session, run)
    assert [s.step_key for s in (find, group, prepare)] == ["find", "group", "prepare"]
    assert all(s.status == "succeeded" for s in (find, group, prepare))
    assert find.input_summary_json == {"from": "2026-11-16", "to": "2026-12-16", "property_id": None}
    assert find.output_summary_json == {
        "found": 2,
        "leases": 1,
        "insurance_policies": 1,
        "compliance_certificates": 0,
        "truncated": False,
    }
    assert group.output_summary_json == {"properties": 1, "records_without_property": 1}
    assert prepare.output_summary_json == {"records": 2}
    assert run.input_summary_json == {"property_id": None, "within_days": 30}


def test_the_window_includes_today_and_its_last_day_but_not_the_past_or_beyond(
    world: World, db_session: Session
) -> None:
    for number, offset in (("YESTERDAY", -1), ("TODAY", 0), ("DAY-60", 60), ("DAY-61", 61)):
        add_policy(
            db_session, world.ws_a, world.user_a, world.prop_a, TODAY + timedelta(days=offset), number
        )

    result = run_review(db_session, world).output_summary_json

    references = [i["reference"] for g in result["properties"] for i in g["items"]]
    assert references == ["TODAY", "DAY-60"]


def test_records_without_a_property_form_their_own_group(world: World, db_session: Session) -> None:
    add_policy(db_session, world.ws_a, world.user_a, None, TODAY + timedelta(days=3), "LOOSE")

    (group,) = run_review(db_session, world).output_summary_json["properties"]

    assert group["property_id"] is None
    assert group["property_name"] is None
    assert group["count"] == 1


def test_the_review_can_be_limited_to_one_property(world: World, db_session: Session) -> None:
    end = TODAY + timedelta(days=10)
    add_policy(db_session, world.ws_a, world.user_a, world.prop_a, end, "MINE")
    add_policy(db_session, world.ws_a, world.user_a, world.prop_a2, end, "SIBLING")
    add_policy(db_session, world.ws_a, world.user_a, None, end, "NO-PROPERTY")

    run = run_review(db_session, world, property_id=world.prop_a.id)

    assert run.property_id == world.prop_a.id
    (group,) = run.output_summary_json["properties"]
    assert [i["reference"] for i in group["items"]] == ["MINE"]


def test_another_workspaces_records_are_never_included(world: World, db_session: Session) -> None:
    end = TODAY + timedelta(days=10)
    add_policy(db_session, world.ws_b, world.user_b, world.prop_b, end, "FOREIGN")
    add_policy(db_session, world.ws_a, world.user_a, world.prop_a, end, "MINE")

    result = run_review(db_session, world).output_summary_json

    references = [i["reference"] for g in result["properties"] for i in g["items"]]
    assert references == ["MINE"]


def test_nothing_expiring_is_a_successful_empty_result(world: World, db_session: Session) -> None:
    run = run_review(db_session, world)

    assert run.status == "succeeded"
    assert run.output_summary_json["total"] == 0
    assert run.output_summary_json["properties"] == []


def test_a_kind_that_hits_the_cap_is_cut_off_and_says_so(
    world: World, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.workflows.expiry_review.MAX_PER_KIND", 2)
    for index in range(3):
        add_policy(
            db_session, world.ws_a, world.user_a, world.prop_a,
            TODAY + timedelta(days=index + 1), f"POL-{index}",
        )

    run = run_review(db_session, world)

    result = run.output_summary_json
    assert result["truncated"] is True
    assert result["total"] == 2
    assert [i["reference"] for i in result["properties"][0]["items"]] == ["POL-0", "POL-1"]
    find, _, _ = steps_of(db_session, run)
    assert find.output_summary_json["truncated"] is True


@pytest.mark.parametrize("days", [0, -1, 366])
def test_a_window_outside_1_to_365_days_is_refused(days: int) -> None:
    with pytest.raises(ValueError):
        ExpiryReviewParams(within_days=days)