import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    ApprovalRequest,
    Document,
    Lease,
    Property,
    PropertyLedgerEntry,
    User,
    WorkflowRun,
    WorkflowStepRun,
    Workspace,
)
from app.workflows.engine import run_workflow
from app.workflows.reminders import (
    REMINDER_DRAFT,
    ReminderDraftParams,
    ReminderDraftPayload,
)

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

TODAY = date(2026, 11, 16)
BASE_TIME = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
OVERDUE_DUE = date(2026, 10, 1)


@dataclass
class World:
    ws_a: Workspace
    ws_b: Workspace
    user_a: User
    user_b: User
    overdue: Property  # unpaid charge, active
    archived: Property  # unpaid charge, but archived
    empty: Property  # active, no ledger entries
    paid: Property  # active, charge fully paid
    foreign: Property  # unpaid charge in another workspace


def add_property(db: Session, workspace: Workspace, code: str, status: str = "active") -> Property:
    prop = Property(
        workspace_id=workspace.id,
        property_code=code,
        name=f"Property {code}",
        property_type="residential",
        city="Pune",
        country_code="IN",
        status=status,
    )
    db.add(prop)
    db.flush()
    return prop


def add_entry(
    db: Session, prop: Property, entry_type: str, amount: str, due: date | None = None
) -> PropertyLedgerEntry:
    entry = PropertyLedgerEntry(
        workspace_id=prop.workspace_id,
        property_id=prop.id,
        entry_type=entry_type,
        amount=Decimal(amount),
        currency_code="INR",
        due_date=due,
        posted_at=BASE_TIME,
    )
    db.add(entry)
    db.flush()
    return entry


@pytest.fixture
def world(
    make_workspace: Callable[[str], Workspace],
    make_user: Callable[[str, Workspace, str], User],
    db_session: Session,
) -> World:
    ws_a = make_workspace("ws-a")
    ws_b = make_workspace("ws-b")
    built = World(
        ws_a=ws_a,
        ws_b=ws_b,
        user_a=make_user("a@example.com", ws_a, "property_manager"),
        user_b=make_user("b@example.com", ws_b, "property_manager"),
        overdue=add_property(db_session, ws_a, "P-1"),
        archived=add_property(db_session, ws_a, "P-2", status="archived"),
        empty=add_property(db_session, ws_a, "P-3"),
        paid=add_property(db_session, ws_a, "P-4"),
        foreign=add_property(db_session, ws_b, "P-9"),
    )
    add_entry(db_session, built.overdue, "charge", "100.00", OVERDUE_DUE)
    add_entry(db_session, built.archived, "charge", "100.00", OVERDUE_DUE)
    add_entry(db_session, built.paid, "charge", "100.00", OVERDUE_DUE)
    add_entry(db_session, built.paid, "payment", "100.00")
    add_entry(db_session, built.foreign, "charge", "100.00", OVERDUE_DUE)
    return built


def run(db: Session, world: World, **settings_: Any) -> WorkflowRun:
    return run_workflow(
        db,
        REMINDER_DRAFT,
        workspace_id=world.ws_a.id,
        user_id=world.user_a.id,
        params=ReminderDraftParams(**settings_),
        today=TODAY,
    )


def approvals_of(db: Session, workspace: Workspace) -> list[ApprovalRequest]:
    return list(
        db.execute(
            select(ApprovalRequest)
            .where(ApprovalRequest.workspace_id == workspace.id)
            .order_by(ApprovalRequest.created_at, ApprovalRequest.id)
        ).scalars()
    )


def test_only_active_properties_with_overdue_charges_get_a_pending_draft(
    world: World, db_session: Session
) -> None:
    result_run = run(db_session, world)

    assert result_run.status == "succeeded"
    (draft,) = approvals_of(db_session, world.ws_a)
    assert draft.target_type == "property"
    assert draft.target_id == world.overdue.id
    assert draft.action_type == "reminder_draft"
    assert draft.status == "pending"
    assert draft.requested_by == world.user_a.id
    assert draft.workflow_run_id == result_run.id
    assert draft.workspace_id == world.ws_a.id
    assert draft.decision_by is None
    assert draft.decision_at is None

    result = result_run.output_summary_json
    assert result["properties_checked"] == 3  # the archived one is not even looked at
    assert result["properties_overdue"] == 1
    assert result["drafts_created"] == 1
    assert result["already_pending"] == 0
    assert result["drafts"][0]["approval_id"] == str(draft.id)
    assert result["drafts"][0]["property_name"] == "Property P-1"
    assert result["drafts"][0]["currencies"] == [{"currency_code": "INR", "overdue_amount": "100.00"}]


def test_the_saved_draft_is_a_valid_payload_with_exact_numbers(
    world: World, db_session: Session
) -> None:
    run(db_session, world)
    (draft,) = approvals_of(db_session, world.ws_a)

    payload = ReminderDraftPayload.model_validate(draft.proposed_payload_json)

    assert payload.property_id == world.overdue.id
    assert payload.as_of == TODAY
    assert payload.generated_by == "workflow"
    assert payload.model is None
    (item,) = payload.overdue
    assert item.overdue_amount == Decimal("100.00")
    assert item.oldest_due_date == OVERDUE_DUE
    assert item.max_days_overdue == 46  # 1 October to 16 November
    assert len(payload.source_ledger_entry_ids) == 1
    assert "INR 100.00" in payload.body
    assert "Property P-1" in payload.body
    assert payload.body.endswith(f"Kind regards,\n{world.ws_a.name}")


def test_the_latest_approved_lease_is_mentioned_and_recorded(world: World, db_session: Session) -> None:
    token = uuid.uuid4().hex
    document = Document(
        workspace_id=world.ws_a.id,
        uploaded_by=world.user_a.id,
        original_filename="lease.pdf",
        mime_type="application/pdf",
        file_size_bytes=10,
        sha256=token * 2,
        storage_key=f"key-{token}",
        status="approved",
        document_type="lease",
    )
    db_session.add(document)
    db_session.flush()
    db_session.add(
        Lease(
            workspace_id=world.ws_a.id,
            property_id=world.overdue.id,
            source_document_id=document.id,
            lease_reference="LEASE-REF-7",
            start_date=date(2025, 1, 1),
            end_date=date(2026, 12, 31),
            rent_amount=Decimal("100.00"),
            currency_code="INR",
            approved_by=world.user_a.id,
            approved_at=datetime.now(UTC),
        )
    )
    db_session.flush()

    run(db_session, world)

    (draft,) = approvals_of(db_session, world.ws_a)
    payload = ReminderDraftPayload.model_validate(draft.proposed_payload_json)
    assert "(lease LEASE-REF-7)" in payload.body
    assert payload.source_document_ids == [document.id]


def test_running_again_does_not_duplicate_a_pending_draft(world: World, db_session: Session) -> None:
    first = run(db_session, world)
    second = run(db_session, world)

    assert len(approvals_of(db_session, world.ws_a)) == 1
    result = second.output_summary_json
    assert result["drafts_created"] == 0
    assert result["already_pending"] == 1
    assert result["properties_overdue"] == 1
    assert result["skipped"] == [
        {
            "property_id": str(world.overdue.id),
            "property_name": "Property P-1",
            "reason": "ALREADY_PENDING",
        }
    ]
    assert first.id != second.id


def test_after_a_decision_a_new_draft_can_be_made(world: World, db_session: Session) -> None:
    run(db_session, world)
    (first,) = approvals_of(db_session, world.ws_a)
    first.decision_by = world.user_a.id
    first.decision_at = datetime.now(UTC)
    first.decision_note = "Not now."
    first.status = "rejected"
    db_session.flush()

    second = run(db_session, world)

    assert second.output_summary_json["drafts_created"] == 1
    statuses = sorted(item.status for item in approvals_of(db_session, world.ws_a))
    assert statuses == ["pending", "rejected"]


def test_a_run_can_be_limited_to_one_property(world: World, db_session: Session) -> None:
    add_entry(db_session, world.empty, "charge", "50.00", OVERDUE_DUE)

    result_run = run(db_session, world, property_id=world.empty.id)

    (draft,) = approvals_of(db_session, world.ws_a)
    assert draft.target_id == world.empty.id
    assert result_run.output_summary_json["properties_checked"] == 1


def test_nothing_overdue_anywhere_is_a_successful_run_with_no_drafts(
    world: World, db_session: Session
) -> None:
    result_run = run(db_session, world, property_id=world.paid.id)

    assert result_run.status == "succeeded"
    assert result_run.output_summary_json["drafts_created"] == 0
    assert approvals_of(db_session, world.ws_a) == []


def test_another_workspace_is_never_touched(world: World, db_session: Session) -> None:
    run(db_session, world)

    assert approvals_of(db_session, world.ws_b) == []


def test_the_steps_are_recorded_with_counts(world: World, db_session: Session) -> None:
    result_run = run(db_session, world)

    steps = list(
        db_session.execute(
            select(WorkflowStepRun)
            .where(WorkflowStepRun.run_id == result_run.id)
            .order_by(WorkflowStepRun.step_order)
        ).scalars()
    )
    assert [s.step_key for s in steps] == ["find_overdue", "build_drafts", "save_drafts", "prepare"]
    assert all(s.status == "succeeded" for s in steps)
    assert steps[0].output_summary_json == {
        "properties_checked": 3,
        "properties_overdue": 1,
        "truncated": False,
    }
    assert steps[1].output_summary_json == {"drafts_built": 1}
    assert steps[2].output_summary_json == {"created": 1, "already_pending": 0}


def test_nothing_is_ever_marked_as_sent(world: World, db_session: Session) -> None:
    run(db_session, world)

    (draft,) = approvals_of(db_session, world.ws_a)
    assert draft.status == "pending"  # the only way forward is a person's decision
    assert "sent" not in draft.status