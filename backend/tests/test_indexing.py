import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import EMBEDDING_DIMENSIONS, EmbedResult
from app.ai.ollama import OllamaError
from app.core.config import settings
from app.documents.indexing import index_document
from app.models import Document, DocumentChunk, User, Workspace

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")


def axis(position: int) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMENSIONS
    vector[position] = 1.0
    return vector


class FakeEmbedder:
    """Gives every passage the vector of the first keyword it contains. It never talks to a model."""

    model = "fake-embed"

    def __init__(self) -> None:
        self.calls = 0
        self.texts: list[str] = []

    def embed_documents(self, texts: Sequence[str]) -> EmbedResult:
        self.calls += 1
        self.texts.extend(texts)
        keywords = [("insurance", 0), ("lease", 1), ("fire", 2)]
        vectors = []
        for text in texts:
            position = next((i for word, i in keywords if word in text.lower()), 3)
            vectors.append(axis(position))
        return EmbedResult(vectors=vectors, prompt_tokens=None, total_seconds=0.0, load_seconds=0.0)


class RaisingEmbedder:
    model = "fake-embed"

    def __init__(self, code: str) -> None:
        self.code = code

    def embed_documents(self, texts: Sequence[str]) -> EmbedResult:
        raise OllamaError(self.code)


class ShortEmbedder:
    """Returns one vector too few."""

    model = "fake-embed"

    def embed_documents(self, texts: Sequence[str]) -> EmbedResult:
        return EmbedResult(
            vectors=[axis(0) for _ in texts[:-1]],
            prompt_tokens=None,
            total_seconds=0.0,
            load_seconds=0.0,
        )


@dataclass
class World:
    ws: Workspace
    user: User


@pytest.fixture
def world(
    make_workspace: Callable[[str], Workspace],
    make_user: Callable[[str, Workspace, str], User],
) -> World:
    ws = make_workspace("ws-index")
    return World(ws=ws, user=make_user("index-test@example.com", ws, "property_manager"))


def add_document(db: Session, world: World) -> Document:
    token = uuid.uuid4().hex
    document = Document(
        workspace_id=world.ws.id,
        uploaded_by=world.user.id,
        original_filename="sample.pdf",
        mime_type="application/pdf",
        file_size_bytes=10,
        sha256=token * 2,
        storage_key=f"key-{token}",
        status="processing",
    )
    db.add(document)
    db.flush()
    return document


def chunks_of(db: Session, document: Document) -> list[DocumentChunk]:
    return list(
        db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document.id)
            .order_by(DocumentChunk.chunk_index)
        ).scalars()
    )


def test_each_page_becomes_a_chunk_with_its_page_number_and_embedding(
    world: World, db_session: Session
) -> None:
    document = add_document(db_session, world)
    embedder = FakeEmbedder()
    pages = {1: "Insurance certificate for the building.", 2: "The lease says rent is due monthly."}

    saved = index_document(db_session, document, pages, embedder)

    assert saved == 2
    assert embedder.calls == 1
    chunks = chunks_of(db_session, document)
    assert [c.chunk_index for c in chunks] == [0, 1]
    assert [(c.page_start, c.page_end) for c in chunks] == [(1, 1), (2, 2)]
    assert chunks[0].chunk_text == "Insurance certificate for the building."
    assert all(c.workspace_id == world.ws.id for c in chunks)
    assert all(c.embedding_model == "fake-embed" for c in chunks)
    assert all(c.token_count is not None and c.token_count > 0 for c in chunks)
    assert chunks[0].embedding == axis(0)  # the vector survives a round trip through the database
    assert chunks[1].embedding == axis(1)


def test_a_document_with_no_text_makes_no_chunks_and_never_calls_the_embedder(
    world: World, db_session: Session
) -> None:
    document = add_document(db_session, world)
    embedder = FakeEmbedder()

    saved = index_document(db_session, document, {1: "  ", 2: ""}, embedder)

    assert saved == 0
    assert embedder.calls == 0
    assert chunks_of(db_session, document) == []


def test_indexing_again_replaces_the_old_chunks(world: World, db_session: Session) -> None:
    document = add_document(db_session, world)
    embedder = FakeEmbedder()
    index_document(db_session, document, {1: "Old insurance text.", 2: "Old lease text."}, embedder)

    index_document(db_session, document, {1: "Fire certificate only."}, embedder)

    chunks = chunks_of(db_session, document)
    assert [c.chunk_text for c in chunks] == ["Fire certificate only."]


def test_text_that_becomes_empty_removes_the_old_chunks(world: World, db_session: Session) -> None:
    document = add_document(db_session, world)
    embedder = FakeEmbedder()
    index_document(db_session, document, {1: "Insurance text."}, embedder)

    saved = index_document(db_session, document, {1: ""}, embedder)

    assert saved == 0
    assert chunks_of(db_session, document) == []


def test_a_failed_embedding_leaves_the_old_chunks_untouched(
    world: World, db_session: Session
) -> None:
    document = add_document(db_session, world)
    index_document(db_session, document, {1: "Insurance text."}, FakeEmbedder())

    with pytest.raises(OllamaError) as info:
        index_document(db_session, document, {1: "Different text."}, RaisingEmbedder("OLLAMA_UNAVAILABLE"))

    assert info.value.code == "OLLAMA_UNAVAILABLE"
    assert [c.chunk_text for c in chunks_of(db_session, document)] == ["Insurance text."]


def test_the_wrong_number_of_vectors_is_refused_and_nothing_is_saved(
    world: World, db_session: Session
) -> None:
    document = add_document(db_session, world)

    with pytest.raises(OllamaError) as info:
        index_document(db_session, document, {1: "First page.", 2: "Second page."}, ShortEmbedder())

    assert info.value.code == "OLLAMA_BAD_RESPONSE"
    assert chunks_of(db_session, document) == []