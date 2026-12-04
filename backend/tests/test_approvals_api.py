import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import ApprovalRequest, Property, User, Workspace
from app.workflows.reminders import ReminderDraftPayload

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

ADMIN_A = "a-admin@example.com"
MANAGER_A = "a-manager@example.com"
REVIEWER_A = "a-reviewer@example.com"
VIEWER_A = "a-viewer@example.com"
MANAGER_B = "b-manager@example.com"
LIST = "/api/v1/approvals"
BASE_TIME = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)


@dataclass
class World:
    ws_a: Workspace
    ws_b: Workspace
    manager_a: User
    reviewer_a: User
    prop_a: Property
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
    manager_a = make_user(MANAGER_A, ws_a, "property_manager")
    reviewer_a = make_user(REVIEWER_A, ws_a, "reviewer")
    make_user(VIEWER_A, ws_a, "viewer")
    make_user(MANAGER_B, ws_b, "property_manager")
    return World(
        ws_a=ws_a,
        ws_b=ws_b,
        manager_a=manager_a,
        reviewer_a=reviewer_a,
        prop_a=add_property(db_session, ws_a, "P-1"),
        prop_b=add_property(db_session, ws_b, "P-9"),
    )


def valid_payload(prop: Property) -> dict[str, Any]:
    return {
        "subject": f"Payment reminder: {prop.name}",
        "body": "Dear tenant,\n\nA friendly reminder.\n\nKind regards,\nTest",
        "property_id": str(prop.id),
        "property_name": prop.name,
        "as_of": "2026-11-16",
        "overdue": [
            {
                "currency_code": "INR",
                "overdue_amount": "100.00",
                "oldest_due_date": "2026-10-01",
                "max_days_overdue": 46,
                "charges": [
                    {
                        "ledger_entry_id": str(uuid.uuid4()),
                        "due_date": "2026-10-01",
                        "unsettled_amount": "100.00",
                        "days_overdue": 46,
                    }
                ],
            }
        ],
        "source_ledger_entry_ids": [str(uuid.uuid4())],
        "source_document_ids": [],
        "generated_by": "workflow",
        "model": None,
        "prompt_version": None,
    }


def add_request(
    db: Session,
    world: World,
    prop: Property,
    *,
    status: str = "pending",
    payload: dict[str, Any] | None = None,
    action: str = "reminder_draft",
    created_at: datetime = BASE_TIME,
    decided_by: User | None = None,
) -> ApprovalRequest:
    values: dict[str, Any] = {
        "workspace_id": prop.workspace_id,
        "requested_by": world.manager_a.id,
        "target_type": "property",
        "target_id": prop.id,
        "action_type": action,
        "proposed_payload_json": payload if payload is not None else valid_payload(prop),
        "status": status,
        "created_at": created_at,
    }
    if status in ("approved", "rejected"):
        values["decision_by"] = (decided_by or world.reviewer_a).id
        values["decision_at"] = created_at + timedelta(hours=1)
        values["decision_note"] = "Not now." if status == "rejected" else None
    row = ApprovalRequest(**values)
    db.add(row)
    db.flush()
    return row


def csrf(test_client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": test_client.cookies.get(settings.csrf_cookie_name) or ""}


def decide(test_client: TestClient, row: ApprovalRequest, body: dict[str, Any]) -> Response:
    return test_client.post(f"{LIST}/{row.id}/decision", json=body, headers=csrf(test_client))


def test_everything_requires_login(client: TestClient) -> None:
    some = uuid.uuid4()
    assert client.get(LIST).status_code == 401
    assert client.get(f"{LIST}/{some}").status_code == 401
    assert client.post(f"{LIST}/{some}/decision", json={"decision": "approve"}).status_code == 401


@pytest.mark.parametrize("email", [ADMIN_A, MANAGER_A, REVIEWER_A, VIEWER_A])
def test_every_role_can_read_the_queue_and_one_request(
    world: World, login: Callable[[str], TestClient], db_session: Session, email: str
) -> None:
    row = add_request(db_session, world, world.prop_a)
    member = login(email)

    listing = member.get(LIST)
    one = member.get(f"{LIST}/{row.id}")

    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert one.status_code == 200
    assert one.json()["payload"]["property_name"] == "Property P-1"


def test_a_request_shows_its_details_and_who_asked(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    row = add_request(db_session, world, world.prop_a)

    body = login(VIEWER_A).get(f"{LIST}/{row.id}").json()

    assert body["id"] == str(row.id)
    assert body["action_type"] == "reminder_draft"
    assert body["target_type"] == "property"
    assert body["target_id"] == str(world.prop_a.id)
    assert body["status"] == "pending"
    assert body["requested_by_name"] == world.manager_a.display_name
    assert body["decision_by_name"] is None
    assert body["decision_at"] is None
    assert body["payload"]["subject"] == "Payment reminder: Property P-1"


def test_the_queue_shows_pending_requests_by_default_and_can_filter_by_status(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    pending = add_request(db_session, world, world.prop_a)
    approved = add_request(db_session, world, world.prop_a, status="approved")
    rejected = add_request(db_session, world, world.prop_a, status="rejected")
    viewer = login(VIEWER_A)

    def ids(**params: str) -> set[str]:
        return {item["id"] for item in viewer.get(LIST, params=params).json()["items"]}

    assert ids() == {str(pending.id)}
    assert ids(status="approved") == {str(approved.id)}
    assert ids(status="rejected") == {str(rejected.id)}
    assert ids(status="all") == {str(pending.id), str(approved.id), str(rejected.id)}
    assert ids(action_type="reminder_draft", status="all") == ids(status="all")
    assert ids(action_type="something_else", status="all") == set()


def test_the_queue_lists_newest_first_with_paging(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    old = add_request(db_session, world, world.prop_a, status="approved", created_at=BASE_TIME)
    mid = add_request(
        db_session, world, world.prop_a, status="approved", created_at=BASE_TIME + timedelta(days=1)
    )
    new = add_request(
        db_session, world, world.prop_a, status="approved", created_at=BASE_TIME + timedelta(days=2)
    )
    viewer = login(VIEWER_A)

    first = viewer.get(LIST, params={"status": "approved", "limit": 2}).json()
    second = viewer.get(LIST, params={"status": "approved", "limit": 2, "offset": 2}).json()

    assert first["total"] == 3
    assert [item["id"] for item in first["items"]] == [str(new.id), str(mid.id)]
    assert [item["id"] for item in second["items"]] == [str(old.id)]


@pytest.mark.parametrize(
    "params", [{"status": "bogus"}, {"limit": 0}, {"limit": 101}, {"offset": -1}]
)
def test_bad_queue_parameters_are_refused(
    world: World, login: Callable[[str], TestClient], params: dict[str, Any]
) -> None:
    assert login(VIEWER_A).get(LIST, params=params).status_code == 422


def test_another_workspaces_requests_are_invisible(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    theirs = add_request(db_session, world, world.prop_b)

    assert login(VIEWER_A).get(LIST).json()["total"] == 0
    assert login(VIEWER_A).get(f"{LIST}/{theirs.id}").status_code == 404
    assert login(MANAGER_B).get(f"{LIST}/{theirs.id}").status_code == 200


def test_an_unknown_request_is_not_found_and_a_bad_id_is_refused(
    world: World, login: Callable[[str], TestClient]
) -> None:
    viewer = login(VIEWER_A)

    assert viewer.get(f"{LIST}/{uuid.uuid4()}").status_code == 404
    assert viewer.get(f"{LIST}/not-a-uuid").status_code == 422


@pytest.mark.parametrize(
    ("email", "allowed"),
    [(ADMIN_A, True), (REVIEWER_A, True), (MANAGER_A, False), (VIEWER_A, False)],
)
def test_only_admins_and_reviewers_can_decide(
    world: World, login: Callable[[str], TestClient], db_session: Session, email: str, allowed: bool
) -> None:
    row = add_request(db_session, world, world.prop_a)

    response = decide(login(email), row, {"decision": "approve"})

    assert response.status_code == (200 if allowed else 403)
    db_session.refresh(row)
    assert row.status == ("approved" if allowed else "pending")


def test_deciding_needs_the_csrf_header(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    row = add_request(db_session, world, world.prop_a)

    response = login(REVIEWER_A).post(f"{LIST}/{row.id}/decision", json={"decision": "approve"})

    assert response.status_code == 403
    db_session.refresh(row)
    assert row.status == "pending"


def test_approving_records_who_and_when_and_changes_nothing_else(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    row = add_request(db_session, world, world.prop_a)
    before = dict(row.proposed_payload_json)

    response = decide(login(REVIEWER_A), row, {"decision": "approve", "note": "Looks right."})

    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "approved"
    assert body["decision_by_name"] == world.reviewer_a.display_name
    assert body["decision_note"] == "Looks right."
    assert body["decision_at"] is not None
    db_session.refresh(row)
    assert row.decision_by == world.reviewer_a.id
    assert row.proposed_payload_json == before  # the draft itself is untouched


def test_rejecting_needs_a_reason_and_records_it(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    row = add_request(db_session, world, world.prop_a)
    reviewer = login(REVIEWER_A)

    assert decide(reviewer, row, {"decision": "reject"}).status_code == 422
    db_session.refresh(row)
    assert row.status == "pending"

    response = decide(reviewer, row, {"decision": "reject", "note": "The tenant already paid."})

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert response.json()["decision_note"] == "The tenant already paid."


def test_a_request_can_only_be_decided_once(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    row = add_request(db_session, world, world.prop_a)
    reviewer = login(REVIEWER_A)

    assert decide(reviewer, row, {"decision": "approve"}).status_code == 200
    assert decide(reviewer, row, {"decision": "reject", "note": "changed my mind"}).status_code == 409
    assert decide(reviewer, row, {"decision": "approve"}).status_code == 409
    db_session.refresh(row)
    assert row.status == "approved"


@pytest.mark.parametrize("status", ["approved", "rejected", "expired", "cancelled"])
def test_a_request_that_is_not_pending_cannot_be_decided(
    world: World, login: Callable[[str], TestClient], db_session: Session, status: str
) -> None:
    row = add_request(db_session, world, world.prop_a, status=status)

    assert decide(login(REVIEWER_A), row, {"decision": "approve"}).status_code == 409


def test_approving_is_refused_once_the_property_is_no_longer_active(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    row = add_request(db_session, world, world.prop_a)
    world.prop_a.status = "archived"
    db_session.flush()
    reviewer = login(REVIEWER_A)

    refused = decide(reviewer, row, {"decision": "approve"})
    rejected = decide(reviewer, row, {"decision": "reject", "note": "Property archived."})

    assert refused.status_code == 409
    assert "no longer active" in refused.json()["detail"]
    assert rejected.status_code == 200  # a person can always say no


def test_a_damaged_draft_cannot_be_approved_but_can_be_rejected(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    row = add_request(db_session, world, world.prop_a, payload={"subject": "only a subject"})
    reviewer = login(REVIEWER_A)

    refused = decide(reviewer, row, {"decision": "approve"})
    rejected = decide(reviewer, row, {"decision": "reject", "note": "Damaged."})

    assert refused.status_code == 409
    assert "damaged" in refused.json()["detail"]
    assert rejected.status_code == 200


def test_a_kind_of_request_that_is_not_supported_cannot_be_approved(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    row = add_request(db_session, world, world.prop_a, action="send_payment")

    assert decide(login(REVIEWER_A), row, {"decision": "approve"}).status_code == 409


def test_another_workspaces_request_cannot_be_decided(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    theirs = add_request(db_session, world, world.prop_b)

    assert decide(login(REVIEWER_A), theirs, {"decision": "approve"}).status_code == 404
    db_session.refresh(theirs)
    assert theirs.status == "pending"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"decision": "maybe"},
        {"decision": "approve", "note": ""},
        {"decision": "approve", "note": "x" * 1001},
        {"decision": "approve", "decision_by": str(uuid.uuid4())},
        {"decision": "approve", "status": "approved"},
    ],
)
def test_malformed_decisions_are_refused(
    world: World, login: Callable[[str], TestClient], db_session: Session, body: dict[str, Any]
) -> None:
    row = add_request(db_session, world, world.prop_a)

    assert decide(login(REVIEWER_A), row, body).status_code == 422
    db_session.refresh(row)
    assert row.status == "pending"


def test_the_stored_draft_in_the_tests_is_itself_a_valid_payload(world: World) -> None:
    ReminderDraftPayload.model_validate(valid_payload(world.prop_a))
    assert Decimal(valid_payload(world.prop_a)["overdue"][0]["overdue_amount"]) == Decimal("100.00")
    assert date.fromisoformat(valid_payload(world.prop_a)["as_of"]) == date(2026, 11, 16)