import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    Document,
    DocumentPage,
    ExtractedField,
    ExtractionRun,
    User,
    Workspace,
)

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

DOCS = "/api/v1/documents"
ADMIN_A = "a-admin@example.com"
MANAGER_A = "a-manager@example.com"
REVIEWER_A = "a-reviewer@example.com"
VIEWER_A = "a-viewer@example.com"
REVIEWER_B = "b-reviewer@example.com"

INSURANCE_ROWS = [
    ("policy_number", "POL-2027-0042", "POL-2027-0042"),
    ("provider_name", "Example Mutual Insurance", "Example Mutual Insurance"),
    ("coverage_start_date", "1 July 2026", "2026-07-01"),
    ("coverage_end_date", "30 June 2027", "2027-06-30"),
    ("coverage_summary", "Buildings and contents", "Buildings and contents"),
]
REQUIRED_KEYS = ["policy_number", "provider_name", "coverage_start_date", "coverage_end_date"]


@dataclass
class World:
    ws_a: Workspace
    ws_b: Workspace
    manager: User
    reviewer: User


@pytest.fixture
def world(
    make_workspace: Callable[[str], Workspace],
    make_user: Callable[[str, Workspace, str], User],
) -> World:
    ws_a = make_workspace("ws-a")
    ws_b = make_workspace("ws-b")
    make_user(ADMIN_A, ws_a, "admin")
    manager = make_user(MANAGER_A, ws_a, "property_manager")
    reviewer = make_user(REVIEWER_A, ws_a, "reviewer")
    make_user(VIEWER_A, ws_a, "viewer")
    make_user(REVIEWER_B, ws_b, "reviewer")
    return World(ws_a=ws_a, ws_b=ws_b, manager=manager, reviewer=reviewer)


def csrf(test_client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": test_client.cookies.get(settings.csrf_cookie_name) or ""}


def seed_document(
    db: Session,
    world: World,
    status: str = "needs_review",
    document_type: str = "insurance_policy",
) -> Document:
    token = uuid.uuid4().hex
    document = Document(
        workspace_id=world.ws_a.id,
        uploaded_by=world.manager.id,
        original_filename="sample.pdf",
        mime_type="application/pdf",
        file_size_bytes=10,
        sha256=token * 2,
        storage_key=f"key-{token}",
        status=status,
        document_type=document_type,
    )
    db.add(document)
    db.flush()
    return document


def seed_run(
    db: Session,
    document: Document,
    started_at: datetime | None = None,
    notes: list[str] | None = None,
) -> ExtractionRun:
    run = ExtractionRun(
        workspace_id=document.workspace_id,
        document_id=document.id,
        model_name="test-model",
        prompt_version="test-v1",
        status="succeeded",
        validation_errors=notes,
        started_at=started_at or datetime.now(UTC),
        finished_at=datetime.now(UTC),
    )
    db.add(run)
    db.flush()
    return run


def seed_field(
    db: Session,
    run: ExtractionRun,
    key: str,
    raw: str | None,
    normalised: str | None,
) -> ExtractedField:
    field = ExtractedField(
        workspace_id=run.workspace_id,
        document_id=run.document_id,
        extraction_run_id=run.id,
        field_key=key,
        value_json={"raw": raw},
        normalised_value=normalised,
        page_number=1 if raw is not None else None,
        evidence_quote="a quote from the page" if raw is not None else None,
        problems=[],
    )
    db.add(field)
    db.flush()
    return field


def seed_insurance(
    db: Session, world: World
) -> tuple[Document, ExtractionRun, dict[str, ExtractedField]]:
    document = seed_document(db, world)
    run = seed_run(db, document, notes=["TEXT_TRUNCATED"])
    fields = {key: seed_field(db, run, key, raw, norm) for key, raw, norm in INSURANCE_ROWS}
    return document, run, fields


def decide(
    test_client: TestClient, document: Document, field: ExtractedField, **body: str
) -> Response:
    return test_client.patch(
        f"{DOCS}/{document.id}/fields/{field.id}", json=body, headers=csrf(test_client)
    )


def approve_required(
    test_client: TestClient, document: Document, fields: dict[str, ExtractedField]
) -> None:
    for key in REQUIRED_KEYS:
        assert decide(test_client, document, fields[key], action="approve").status_code == 200


def test_reading_requires_login(client: TestClient) -> None:
    assert client.get(f"{DOCS}/{uuid.uuid4()}/extractions").status_code == 401
    assert client.get(f"{DOCS}/{uuid.uuid4()}/pages").status_code == 401


def test_any_member_can_read_the_extraction(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, _, _ = seed_insurance(db_session, world)

    body = login(VIEWER_A).get(f"{DOCS}/{document.id}/extractions").json()

    assert body["document_type"] == "insurance_policy"
    assert body["document_status"] == "needs_review"
    assert body["run"]["model_name"] == "test-model"
    assert body["run"]["notes"] == ["TEXT_TRUNCATED"]
    assert [f["field_key"] for f in body["fields"]] == [key for key, _, _ in INSURANCE_ROWS]
    first = body["fields"][0]
    assert first["label"] == "Policy number"
    assert first["required"] is True
    assert first["raw_value"] == "POL-2027-0042"
    assert first["review_status"] == "pending"
    assert body["fields"][-1]["required"] is False


def test_a_document_with_no_run_reads_as_empty(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document = seed_document(db_session, world, status="ocr_required")

    body = login(VIEWER_A).get(f"{DOCS}/{document.id}/extractions").json()

    assert body["run"] is None
    assert body["fields"] == []


def test_pages_come_back_in_order(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document = seed_document(db_session, world)
    for number, text in ((2, "second"), (1, "first")):
        db_session.add(
            DocumentPage(
                workspace_id=world.ws_a.id,
                document_id=document.id,
                page_number=number,
                extracted_text=text,
                has_text=True,
            )
        )
    db_session.flush()

    items = login(VIEWER_A).get(f"{DOCS}/{document.id}/pages").json()["items"]

    assert [(item["page_number"], item["text"]) for item in items] == [(1, "first"), (2, "second")]


def test_another_workspace_cannot_read_or_decide(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, _, fields = seed_insurance(db_session, world)
    outsider = login(REVIEWER_B)

    assert outsider.get(f"{DOCS}/{document.id}/extractions").status_code == 404
    assert outsider.get(f"{DOCS}/{document.id}/pages").status_code == 404
    assert decide(outsider, document, fields["policy_number"], action="approve").status_code == 404
    assert outsider.post(f"{DOCS}/{document.id}/approve", headers=csrf(outsider)).status_code == 404


@pytest.mark.parametrize("email", [MANAGER_A, VIEWER_A])
def test_only_reviewers_and_admins_can_decide(
    world: World, login: Callable[[str], TestClient], db_session: Session, email: str
) -> None:
    document, _, fields = seed_insurance(db_session, world)
    user = login(email)

    assert decide(user, document, fields["policy_number"], action="approve").status_code == 403
    assert user.post(f"{DOCS}/{document.id}/approve", headers=csrf(user)).status_code == 403
    reject = user.post(
        f"{DOCS}/{document.id}/reject", json={"reason": "no"}, headers=csrf(user)
    )
    assert reject.status_code == 403


def test_deciding_needs_the_csrf_header(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, _, fields = seed_insurance(db_session, world)
    reviewer = login(REVIEWER_A)
    response = reviewer.patch(
        f"{DOCS}/{document.id}/fields/{fields['policy_number'].id}", json={"action": "approve"}
    )
    assert response.status_code == 403


@pytest.mark.parametrize("email", [REVIEWER_A, ADMIN_A])
def test_a_reviewer_or_admin_can_approve_a_field_and_it_records_who_and_when(
    world: World, login: Callable[[str], TestClient], db_session: Session, email: str
) -> None:
    document, _, fields = seed_insurance(db_session, world)

    response = decide(login(email), document, fields["policy_number"], action="approve")

    assert response.status_code == 200
    body = response.json()
    assert body["review_status"] == "approved"
    assert body["reviewed_by"] is not None
    assert body["reviewed_at"] is not None


def test_a_field_with_no_value_or_no_clear_value_cannot_be_approved(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document = seed_document(db_session, world)
    run = seed_run(db_session, document)
    missing = seed_field(db_session, run, "policy_number", None, None)
    ambiguous = seed_field(db_session, run, "coverage_end_date", "03/04/2027", None)
    reviewer = login(REVIEWER_A)

    assert decide(reviewer, document, missing, action="approve").status_code == 422
    assert decide(reviewer, document, ambiguous, action="approve").status_code == 422
    db_session.refresh(missing)
    assert missing.review_status == "pending"


def test_a_corrected_value_is_normalised_and_the_original_is_kept(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, _, fields = seed_insurance(db_session, world)

    response = decide(
        login(REVIEWER_A),
        document,
        fields["coverage_end_date"],
        action="correct",
        value="31 December 2027",
    )

    body = response.json()
    assert response.status_code == 200
    assert body["review_status"] == "corrected"
    assert body["corrected_value"] == "31 December 2027"
    assert body["normalised_value"] == "2027-12-31"
    assert body["raw_value"] == "30 June 2027"  # what the machine found is not lost


@pytest.mark.parametrize("value", ["next week", "03/04/2027", "31 February 2027"])
def test_a_correction_that_is_not_a_clear_date_is_refused(
    world: World, login: Callable[[str], TestClient], db_session: Session, value: str
) -> None:
    document, _, fields = seed_insurance(db_session, world)
    response = decide(
        login(REVIEWER_A), document, fields["coverage_end_date"], action="correct", value=value
    )
    assert response.status_code == 422
    db_session.refresh(fields["coverage_end_date"])
    assert fields["coverage_end_date"].review_status == "pending"


def test_a_text_field_can_be_corrected_too(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, _, fields = seed_insurance(db_session, world)
    response = decide(
        login(REVIEWER_A), document, fields["policy_number"], action="correct", value="  POL-9  "
    )
    assert response.json()["normalised_value"] == "POL-9"


def test_rejecting_a_field_needs_a_reason_and_stores_it(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, _, fields = seed_insurance(db_session, world)
    reviewer = login(REVIEWER_A)

    assert decide(reviewer, document, fields["policy_number"], action="reject").status_code == 422
    done = decide(reviewer, document, fields["policy_number"], action="reject", reason="Wrong number")

    assert done.status_code == 200
    assert done.json()["review_status"] == "rejected"
    assert done.json()["review_note"] == "Wrong number"


@pytest.mark.parametrize(
    "body",
    [
        {"action": "correct"},
        {"action": "approve", "value": "x"},
        {"action": "approve", "reason": "x"},
        {"action": "banana"},
        {"action": "approve", "workspace_id": "abc"},
    ],
)
def test_malformed_decisions_are_refused(
    world: World,
    login: Callable[[str], TestClient],
    db_session: Session,
    body: dict[str, str],
) -> None:
    document, _, fields = seed_insurance(db_session, world)
    reviewer = login(REVIEWER_A)
    response = reviewer.patch(
        f"{DOCS}/{document.id}/fields/{fields['policy_number'].id}",
        json=body,
        headers=csrf(reviewer),
    )
    assert response.status_code == 422


def test_a_decided_field_must_be_changed_before_it_can_be_decided_again(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, _, fields = seed_insurance(db_session, world)
    reviewer = login(REVIEWER_A)
    field = fields["policy_number"]

    assert decide(reviewer, document, field, action="approve").status_code == 200
    assert decide(reviewer, document, field, action="approve").status_code == 409
    assert decide(reviewer, document, field, action="reject", reason="x").status_code == 409


def test_reset_puts_a_field_back_and_recomputes_its_original_value(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, _, fields = seed_insurance(db_session, world)
    reviewer = login(REVIEWER_A)
    field = fields["coverage_end_date"]

    decide(reviewer, document, field, action="correct", value="31 December 2027")
    response = decide(reviewer, document, field, action="reset")

    body = response.json()
    assert response.status_code == 200
    assert body["review_status"] == "pending"
    assert body["reviewed_by"] is None
    assert body["reviewed_at"] is None
    assert body["corrected_value"] is None
    assert body["normalised_value"] == "2027-06-30"  # back to what the document said


def test_there_is_nothing_to_reset_on_a_pending_field(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, _, fields = seed_insurance(db_session, world)
    response = decide(login(REVIEWER_A), document, fields["policy_number"], action="reset")
    assert response.status_code == 409


def test_a_field_from_another_document_is_not_found(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    first, _, _ = seed_insurance(db_session, world)
    _, _, other_fields = seed_insurance(db_session, world)

    response = decide(login(REVIEWER_A), first, other_fields["policy_number"], action="approve")

    assert response.status_code == 404


def test_fields_of_an_older_run_cannot_be_decided(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document = seed_document(db_session, world)
    old_run = seed_run(db_session, document, started_at=datetime.now(UTC) - timedelta(hours=1))
    old_field = seed_field(db_session, old_run, "policy_number", "OLD-1", "OLD-1")
    new_run = seed_run(db_session, document)
    new_field = seed_field(db_session, new_run, "policy_number", "NEW-1", "NEW-1")
    reviewer = login(REVIEWER_A)

    assert decide(reviewer, document, old_field, action="approve").status_code == 409
    assert decide(reviewer, document, new_field, action="approve").status_code == 200

    body = reviewer.get(f"{DOCS}/{document.id}/extractions").json()
    assert [f["raw_value"] for f in body["fields"]] == ["NEW-1"]


def test_fields_are_locked_once_the_document_is_no_longer_awaiting_review(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, _, fields = seed_insurance(db_session, world)
    document.status = "approved"
    db_session.flush()

    response = decide(login(REVIEWER_A), document, fields["policy_number"], action="approve")

    assert response.status_code == 409


def test_a_document_cannot_be_approved_until_required_fields_are_decided(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, _, fields = seed_insurance(db_session, world)
    reviewer = login(REVIEWER_A)

    blocked = reviewer.post(f"{DOCS}/{document.id}/approve", headers=csrf(reviewer))
    assert blocked.status_code == 409
    for label in ("Policy number", "Insurer", "Coverage start date", "Coverage end date"):
        assert label in blocked.json()["detail"]
    assert "Coverage summary" not in blocked.json()["detail"]  # optional fields never block

    approve_required(reviewer, document, fields)
    approved = reviewer.post(f"{DOCS}/{document.id}/approve", headers=csrf(reviewer))

    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    db_session.refresh(document)
    assert document.reviewed_by == world.reviewer.id
    assert document.reviewed_at is not None
    # And now it is locked.
    assert decide(reviewer, document, fields["coverage_summary"], action="approve").status_code == 409
    assert reviewer.post(f"{DOCS}/{document.id}/approve", headers=csrf(reviewer)).status_code == 409


def test_a_rejected_required_field_blocks_approval(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, _, fields = seed_insurance(db_session, world)
    reviewer = login(REVIEWER_A)
    approve_required(reviewer, document, {**fields})
    decide(reviewer, document, fields["policy_number"], action="reset")
    decide(reviewer, document, fields["policy_number"], action="reject", reason="Wrong")

    blocked = reviewer.post(f"{DOCS}/{document.id}/approve", headers=csrf(reviewer))

    assert blocked.status_code == 409
    assert "Policy number" in blocked.json()["detail"]


def test_a_type_with_no_required_fields_can_be_approved(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document = seed_document(db_session, world, document_type="other")
    seed_run(db_session, document)
    reviewer = login(REVIEWER_A)

    response = reviewer.post(f"{DOCS}/{document.id}/approve", headers=csrf(reviewer))

    assert response.status_code == 200


def test_rejecting_a_document_needs_a_reason_and_records_it(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document, _, _ = seed_insurance(db_session, world)
    reviewer = login(REVIEWER_A)
    url = f"{DOCS}/{document.id}/reject"

    assert reviewer.post(url, json={}, headers=csrf(reviewer)).status_code == 422
    assert reviewer.post(url, json={"reason": "  "}, headers=csrf(reviewer)).status_code == 422

    done = reviewer.post(url, json={"reason": "Wrong property"}, headers=csrf(reviewer))

    assert done.status_code == 200
    assert done.json()["status"] == "rejected"
    db_session.refresh(document)
    assert document.review_note == "Wrong property"
    assert document.reviewed_by == world.reviewer.id


def test_a_document_that_needs_ocr_can_be_rejected(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document = seed_document(db_session, world, status="ocr_required", document_type="unknown")
    reviewer = login(REVIEWER_A)
    response = reviewer.post(
        f"{DOCS}/{document.id}/reject", json={"reason": "Scanned"}, headers=csrf(reviewer)
    )
    assert response.status_code == 200


def test_an_approved_document_cannot_be_rejected(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document = seed_document(db_session, world, status="approved")
    reviewer = login(REVIEWER_A)
    response = reviewer.post(
        f"{DOCS}/{document.id}/reject", json={"reason": "Changed my mind"}, headers=csrf(reviewer)
    )
    assert response.status_code == 409