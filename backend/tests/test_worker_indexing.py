import io
import json
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import EMBEDDING_DIMENSIONS, EmbedResult
from app.ai.ollama import ChatResult, OllamaError
from app.core.config import settings
from app.jobs.worker import process_next_job
from app.models import (
    Document,
    DocumentChunk,
    DocumentPage,
    ExtractionRun,
    ProcessingJob,
    User,
    Workspace,
)
from app.storage.local import LocalDocumentStorage

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

WORKER = "test-worker"


def make_pdf(page_texts: list[str | None]) -> bytes:
    document = pymupdf.open()
    for text in page_texts:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
    data = document.tobytes()
    document.close()
    return data


class ScriptedModel:
    """Calls every document 'other'. Counts how often it is used."""

    def __init__(self) -> None:
        self.calls = 0

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        schema: dict[str, Any] | None = None,
        think: bool | None = None,
        num_ctx: int = 4096,
        temperature: float = 0.0,
    ) -> ChatResult:
        self.calls += 1
        return ChatResult(
            content=json.dumps({"document_type": "other"}),
            thinking=None,
            total_seconds=0.0,
            load_seconds=0.0,
            prompt_tokens=100,
            output_tokens=10,
            tokens_per_second=None,
        )


class FakeEmbedder:
    model = "fake-embed"

    def __init__(self) -> None:
        self.calls = 0

    def embed_documents(self, texts: Sequence[str]) -> EmbedResult:
        self.calls += 1
        vector = [0.0] * EMBEDDING_DIMENSIONS
        vector[0] = 1.0
        return EmbedResult(
            vectors=[list(vector) for _ in texts],
            prompt_tokens=None,
            total_seconds=0.0,
            load_seconds=0.0,
        )


class RaisingEmbedder:
    model = "fake-embed"

    def __init__(self, code: str) -> None:
        self.code = code
        self.calls = 0

    def embed_documents(self, texts: Sequence[str]) -> EmbedResult:
        self.calls += 1
        raise OllamaError(self.code)


@pytest.fixture
def ws(make_workspace: Callable[[str], Workspace]) -> Workspace:
    return make_workspace("ws-worker-index")


@pytest.fixture
def user(make_user: Callable[[str, Workspace, str], User], ws: Workspace) -> User:
    return make_user("worker-index@example.com", ws, "property_manager")


@pytest.fixture
def storage(tmp_path: Path) -> LocalDocumentStorage:
    return LocalDocumentStorage(tmp_path)


def seed(
    db: Session, storage: LocalDocumentStorage, ws: Workspace, user: User, data: bytes
) -> tuple[Document, ProcessingJob]:
    document_id = uuid.uuid4()
    stored = storage.save_upload(ws.id, document_id, io.BytesIO(data), 25_000_000)
    document = Document(
        id=document_id,
        workspace_id=ws.id,
        uploaded_by=user.id,
        original_filename="test.pdf",
        mime_type="application/pdf",
        file_size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        storage_key=stored.storage_key,
        status="queued",
    )
    db.add(document)
    db.flush()
    job = ProcessingJob(
        workspace_id=ws.id,
        document_id=document_id,
        job_type="document_ingest",
        idempotency_key=f"document_ingest:{document_id}",
    )
    db.add(job)
    db.flush()
    return document, job


def run_job(
    db: Session,
    storage: LocalDocumentStorage,
    job: ProcessingJob,
    model: ScriptedModel,
    embedder: FakeEmbedder | RaisingEmbedder | None,
) -> bool:
    return process_next_job(db, storage, model, WORKER, only_job_id=job.id, embedder=embedder)


def chunks_of(db: Session, document: Document) -> list[DocumentChunk]:
    return list(
        db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document.id)
            .order_by(DocumentChunk.chunk_index)
        ).scalars()
    )


def pages_of(db: Session, document: Document) -> list[DocumentPage]:
    return list(
        db.execute(select(DocumentPage).where(DocumentPage.document_id == document.id)).scalars()
    )


def test_the_worker_saves_search_chunks_before_reading_the_document(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf(["Alpha page text", "Beta page text"]))
    model = ScriptedModel()
    embedder = FakeEmbedder()

    run_job(db_session, storage, job, model, embedder)

    db_session.refresh(job)
    db_session.refresh(document)
    assert job.status == "succeeded"
    assert document.status == "needs_review"
    assert embedder.calls == 1
    assert model.calls == 1
    chunks = chunks_of(db_session, document)
    assert [(c.chunk_index, c.page_start) for c in chunks] == [(0, 1), (1, 2)]
    assert all(c.workspace_id == ws.id and c.embedding_model == "fake-embed" for c in chunks)


def test_a_failing_embedder_is_retried_and_the_slow_model_is_never_reached(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf(["Some readable text"]))
    model = ScriptedModel()
    embedder = RaisingEmbedder("OLLAMA_UNAVAILABLE")

    run_job(db_session, storage, job, model, embedder)

    db_session.refresh(job)
    db_session.refresh(document)
    assert model.calls == 0  # embedding comes first, so a failure never reaches the slow step
    assert job.status == "queued"
    assert job.error_code == "OLLAMA_UNAVAILABLE"
    assert job.available_at > datetime.now(UTC)
    assert document.status == "queued"
    assert len(pages_of(db_session, document)) == 1  # the extracted text survived
    assert chunks_of(db_session, document) == []
    runs = list(db_session.execute(select(ExtractionRun)).scalars())
    assert [run for run in runs if run.document_id == document.id] == []


def test_a_vector_of_the_wrong_size_is_not_retried(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf(["Some readable text"]))
    model = ScriptedModel()
    embedder = RaisingEmbedder("EMBEDDING_DIMENSION_MISMATCH")

    run_job(db_session, storage, job, model, embedder)

    db_session.refresh(job)
    db_session.refresh(document)
    assert embedder.calls == 1
    assert job.status == "failed"
    assert job.attempt_count == 1
    assert job.error_code == "EMBEDDING_DIMENSION_MISMATCH"
    assert job.error_summary == "The embedding model returned vectors of an unexpected size."
    assert document.status == "failed"


def test_a_pdf_with_no_text_never_reaches_the_embedder_or_the_model(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf([None, None]))
    model = ScriptedModel()
    embedder = FakeEmbedder()

    run_job(db_session, storage, job, model, embedder)

    db_session.refresh(document)
    assert embedder.calls == 0
    assert model.calls == 0
    assert document.status == "ocr_required"
    assert chunks_of(db_session, document) == []


def test_a_retry_replaces_the_chunks_instead_of_duplicating_them(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf(["Alpha page text"]))
    run_job(db_session, storage, job, ScriptedModel(), FakeEmbedder())
    assert len(chunks_of(db_session, document)) == 1

    job.status = "queued"
    job.available_at = datetime.now(UTC) - timedelta(seconds=1)
    db_session.flush()
    run_job(db_session, storage, job, ScriptedModel(), FakeEmbedder())

    assert len(chunks_of(db_session, document)) == 1


def test_without_an_embedder_the_worker_still_reads_the_document(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf(["Alpha page text"]))
    model = ScriptedModel()

    run_job(db_session, storage, job, model, None)

    db_session.refresh(document)
    assert model.calls == 1
    assert document.status == "needs_review"
    assert chunks_of(db_session, document) == []