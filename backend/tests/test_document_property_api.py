import uuid
from collections.abc import Callable
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Document, Property, User, Workspace

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

ADMIN_A = "a-admin@example.com"
MANAGER_A = "a-manager@example.com"
REVIEWER_A = "a-reviewer@example.com"
VIEWER_A = "a-viewer@example.com"
MANAGER_B = "b-manager@example.com"


@dataclass
class World:
    ws_a: Workspace
    ws_b: Workspace
    manager: User


@pytest.fixture
def world(
    make_workspace: Callable[[str], Workspace],
    make_user: Callable[[str, Workspace, str], User],
) -> World:
    ws_a = make_workspace("ws-a")
    ws_b = make_workspace("ws-b")
    make_user(ADMIN_A, ws_a, "admin")
    manager = make_user(MANAGER_A, ws_a, "property_manager")
    make_user(REVIEWER_A, ws_a, "reviewer")
    make_user(VIEWER_A, ws_a, "viewer")
    make_user(MANAGER_B, ws_b, "property_manager")
    return World(ws_a=ws_a, ws_b=ws_b, manager=manager)


def csrf(test_client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": test_client.cookies.get(settings.csrf_cookie_name) or ""}


def seed_document(db: Session, world: World, status: str = "needs_review") -> Document:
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
        document_type="insurance_policy",
    )
    db.add(document)
    db.flush()
    return document


def add_property(db: Session, workspace: Workspace, code: str = "P-1") -> Property:
    prop = Property(
        workspace_id=workspace.id,
        property_code=code,
        name="Sample",
        property_type="residential",
        city="Pune",
        country_code="IN",
    )
    db.add(prop)
    db.flush()
    return prop


def assign(test_client: TestClient, document: Document, property_id: str | None) -> Response:
    return test_client.patch(
        f"/api/v1/documents/{document.id}",
        json={"property_id": property_id},
        headers=csrf(test_client),
    )


def test_assigning_requires_login(client: TestClient) -> None:
    response = client.patch(f"/api/v1/documents/{uuid.uuid4()}", json={"property_id": None})
    assert response.status_code == 401


@pytest.mark.parametrize("email", [ADMIN_A, MANAGER_A, REVIEWER_A])
def test_admins_managers_and_reviewers_can_choose_a_property(
    world: World, login: Callable[[str], TestClient], db_session: Session, email: str
) -> None:
    document = seed_document(db_session, world)
    prop = add_property(db_session, world.ws_a)

    response = assign(login(email), document, str(prop.id))

    assert response.status_code == 200
    assert response.json()["property_id"] == str(prop.id)
    db_session.refresh(document)
    assert document.property_id == prop.id


def test_a_viewer_cannot_choose_a_property(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document = seed_document(db_session, world)
    prop = add_property(db_session, world.ws_a)

    assert assign(login(VIEWER_A), document, str(prop.id)).status_code == 403
    db_session.refresh(document)
    assert document.property_id is None


def test_choosing_a_property_needs_the_csrf_header(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document = seed_document(db_session, world)
    prop = add_property(db_session, world.ws_a)
    manager = login(MANAGER_A)

    response = manager.patch(f"/api/v1/documents/{document.id}", json={"property_id": str(prop.id)})

    assert response.status_code == 403


def test_a_property_from_another_workspace_is_not_found_and_nothing_changes(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document = seed_document(db_session, world)
    foreign = add_property(db_session, world.ws_b)

    assert assign(login(MANAGER_A), document, str(foreign.id)).status_code == 404
    db_session.refresh(document)
    assert document.property_id is None


def test_a_document_from_another_workspace_is_not_found(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document = seed_document(db_session, world)

    assert assign(login(MANAGER_B), document, None).status_code == 404


def test_the_property_can_be_cleared(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document = seed_document(db_session, world)
    document.property_id = add_property(db_session, world.ws_a).id
    db_session.flush()

    response = assign(login(MANAGER_A), document, None)

    assert response.status_code == 200
    assert response.json()["property_id"] is None


def test_an_approved_document_keeps_its_property(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document = seed_document(db_session, world, status="approved")
    prop = add_property(db_session, world.ws_a)

    assert assign(login(MANAGER_A), document, str(prop.id)).status_code == 409
    db_session.refresh(document)
    assert document.property_id is None


def test_a_property_can_be_chosen_before_the_document_is_processed(
    world: World, login: Callable[[str], TestClient], db_session: Session
) -> None:
    document = seed_document(db_session, world, status="queued")
    prop = add_property(db_session, world.ws_a)

    assert assign(login(MANAGER_A), document, str(prop.id)).status_code == 200


@pytest.mark.parametrize(
    "body",
    [{}, {"property_id": "not-a-uuid"}, {"property_id": None, "status": "approved"}],
)
def test_malformed_requests_are_refused(
    world: World,
    login: Callable[[str], TestClient],
    db_session: Session,
    body: dict[str, object],
) -> None:
    document = seed_document(db_session, world)
    manager = login(MANAGER_A)

    response = manager.patch(f"/api/v1/documents/{document.id}", json=body, headers=csrf(manager))

    assert response.status_code == 422