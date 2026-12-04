import uuid
from collections.abc import Callable
from dataclasses import dataclass

import pytest
from sqlalchemy.exc import StatementError
from sqlalchemy.orm import Session

from app.ai.embeddings import EMBEDDING_DIMENSIONS
from app.core.config import settings
from app.documents.search import MAX_TOP_K, search_chunks
from app.models import Document, DocumentChunk, Property, User, Workspace

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

MODEL = "fake-embed"


def axis(position: int) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMENSIONS
    vector[position] = 1.0
    return vector


@dataclass
class World:
    ws_a: Workspace
    ws_b: Workspace
    user_a: User
    user_b: User


@pytest.fixture
def world(
    make_workspace: Callable[[str], Workspace],
    make_user: Callable[[str, Workspace, str], User],
) -> World:
    ws_a = make_workspace("ws-a")
    ws_b = make_workspace("ws-b")
    return World(
        ws_a=ws_a,
        ws_b=ws_b,
        user_a=make_user("a@example.com", ws_a, "property_manager"),
        user_b=make_user("b@example.com", ws_b, "property_manager"),
    )


def add_document(
    db: Session,
    workspace: Workspace,
    user: User,
    *,
    status: str = "approved",
    name: str = "sample.pdf",
    property_id: uuid.UUID | None = None,
) -> Document:
    token = uuid.uuid4().hex
    document = Document(
        workspace_id=workspace.id,
        property_id=property_id,
        uploaded_by=user.id,
        original_filename=name,
        mime_type="application/pdf",
        file_size_bytes=10,
        sha256=token * 2,
        storage_key=f"key-{token}",
        status=status,
    )
    db.add(document)
    db.flush()
    return document


def add_chunk(
    db: Session,
    document: Document,
    vector: list[float],
    *,
    index: int = 0,
    page: int = 1,
    text: str = "a passage",
    model: str = MODEL,
) -> DocumentChunk:
    chunk = DocumentChunk(
        workspace_id=document.workspace_id,
        document_id=document.id,
        chunk_index=index,
        page_start=page,
        page_end=page,
        chunk_text=text,
        token_count=10,
        embedding=vector,
        embedding_model=model,
    )
    db.add(chunk)
    db.flush()
    return chunk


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


def search(db: Session, world: World, vector: list[float], **options: object):
    return search_chunks(
        db,
        workspace_id=world.ws_a.id,
        query_vector=vector,
        embedding_model=MODEL,
        **options,  # type: ignore[arg-type]
    )


def test_the_most_similar_chunk_comes_first_with_its_score_and_citation_details(
    world: World, db_session: Session
) -> None:
    document = add_document(db_session, world.ws_a, world.user_a, name="policy.pdf")
    add_chunk(db_session, document, axis(0), index=0, page=1, text="insurance passage")
    add_chunk(db_session, document, axis(1), index=1, page=2, text="lease passage")

    hits = search(db_session, world, axis(1))

    assert [h.text for h in hits] == ["lease passage", "insurance passage"]
    first = hits[0]
    assert first.score == pytest.approx(1.0, abs=1e-5)
    assert hits[1].score == pytest.approx(0.0, abs=1e-5)
    assert first.document_id == document.id
    assert first.document_name == "policy.pdf"
    assert (first.chunk_index, first.page_start, first.page_end) == (1, 2, 2)


def test_a_partly_similar_chunk_scores_between_the_extremes(
    world: World, db_session: Session
) -> None:
    document = add_document(db_session, world.ws_a, world.user_a)
    blended = [0.0] * EMBEDDING_DIMENSIONS
    blended[0] = 1.0
    blended[1] = 1.0  # halfway between axis 0 and axis 1
    add_chunk(db_session, document, blended, index=0, text="blended")
    add_chunk(db_session, document, axis(2), index=1, text="unrelated")

    hits = search(db_session, world, axis(0))

    assert [h.text for h in hits] == ["blended", "unrelated"]
    assert hits[0].score == pytest.approx(0.7071, abs=1e-3)  # 1 divided by the square root of 2


def test_only_approved_documents_are_searched(world: World, db_session: Session) -> None:
    approved = add_document(db_session, world.ws_a, world.user_a, status="approved")
    add_chunk(db_session, approved, axis(0), text="approved text")
    for status in ("needs_review", "processing", "queued", "rejected", "failed", "ocr_required"):
        hidden = add_document(db_session, world.ws_a, world.user_a, status=status)
        add_chunk(db_session, hidden, axis(0), text=f"hidden {status}")

    hits = search(db_session, world, axis(0))

    assert [h.text for h in hits] == ["approved text"]


def test_only_the_callers_workspace_is_searched(world: World, db_session: Session) -> None:
    mine = add_document(db_session, world.ws_a, world.user_a)
    add_chunk(db_session, mine, axis(0), text="mine")
    theirs = add_document(db_session, world.ws_b, world.user_b)
    add_chunk(db_session, theirs, axis(0), text="theirs")  # an identical vector in another workspace

    hits = search(db_session, world, axis(0))

    assert [h.text for h in hits] == ["mine"]


def test_chunks_from_another_embedding_model_are_ignored(world: World, db_session: Session) -> None:
    document = add_document(db_session, world.ws_a, world.user_a)
    add_chunk(db_session, document, axis(0), index=0, text="current model")
    add_chunk(db_session, document, axis(0), index=1, text="old model", model="other-model")

    hits = search(db_session, world, axis(0))

    assert [h.text for h in hits] == ["current model"]


def test_results_can_be_limited_to_one_property(world: World, db_session: Session) -> None:
    first = add_property(db_session, world.ws_a, "P-1")
    second = add_property(db_session, world.ws_a, "P-2")
    doc_first = add_document(db_session, world.ws_a, world.user_a, property_id=first.id)
    doc_second = add_document(db_session, world.ws_a, world.user_a, property_id=second.id)
    add_chunk(db_session, doc_first, axis(0), text="first property")
    add_chunk(db_session, doc_second, axis(0), text="second property")

    hits = search(db_session, world, axis(0), property_id=first.id)

    assert [h.text for h in hits] == ["first property"]
    assert hits[0].property_id == first.id


def test_results_can_be_limited_to_chosen_documents(world: World, db_session: Session) -> None:
    keep = add_document(db_session, world.ws_a, world.user_a)
    skip = add_document(db_session, world.ws_a, world.user_a)
    add_chunk(db_session, keep, axis(0), text="kept")
    add_chunk(db_session, skip, axis(0), text="skipped")

    assert [h.text for h in search(db_session, world, axis(0), document_ids=[keep.id])] == ["kept"]
    assert search(db_session, world, axis(0), document_ids=[]) == []


def test_a_document_id_from_another_workspace_finds_nothing(
    world: World, db_session: Session
) -> None:
    theirs = add_document(db_session, world.ws_b, world.user_b)
    add_chunk(db_session, theirs, axis(0))

    assert search(db_session, world, axis(0), document_ids=[theirs.id]) == []


def test_top_k_limits_the_number_of_results(world: World, db_session: Session) -> None:
    document = add_document(db_session, world.ws_a, world.user_a)
    for position in range(5):
        add_chunk(db_session, document, axis(position), index=position, text=f"chunk {position}")

    hits = search(db_session, world, axis(0), top_k=2)

    assert len(hits) == 2
    assert hits[0].text == "chunk 0"


def test_when_nothing_is_searchable_the_result_is_empty(world: World, db_session: Session) -> None:
    assert search(db_session, world, axis(0)) == []


@pytest.mark.parametrize("top_k", [0, -1, MAX_TOP_K + 1])
def test_top_k_outside_the_allowed_range_is_refused(
    world: World, db_session: Session, top_k: int
) -> None:
    with pytest.raises(ValueError, match="top_k"):
        search(db_session, world, axis(0), top_k=top_k)


def test_a_question_vector_of_the_wrong_size_is_refused(world: World, db_session: Session) -> None:
    with pytest.raises(StatementError, match="exactly"):
        search(db_session, world, [1.0, 0.0, 0.0])