import io
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.ollama import ChatResult, OllamaError
from app.core.config import settings
from app.documents.extractor import ChatModel
from app.documents.prompts import PROMPT_VERSION
from app.jobs.worker import process_next_job
from app.models import (
    Document,
    DocumentPage,
    ExtractedField,
    ExtractionRun,
    ProcessingJob,
    User,
    Workspace,
)
from app.storage.local import LocalDocumentStorage

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

WORKER = "test-worker"

INSURANCE_TEXT = (
    "INSURANCE CERTIFICATE\n"
    "Policy number: POL-2027-0042\n"
    "Insurer: Example Mutual Insurance\n"
    "Coverage start date: 1 July 2026\n"
    "Policy expiry date: 30 June 2027\n"
    "Coverage: Buildings and contents up to INR 5,000,000."
)


def make_pdf(page_texts: list[str | None]) -> bytes:
    """A real PDF. None means a page with no text at all, like a blank or scanned page."""
    document = pymupdf.open()
    for text in page_texts:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
    data = document.tobytes()
    document.close()
    return data


class ScriptedModel:
    """Replies from a script. It never talks to a real model."""

    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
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
            content=self.replies.pop(0),
            thinking=None,
            total_seconds=0.0,
            load_seconds=0.0,
            prompt_tokens=100,
            output_tokens=10,
            tokens_per_second=None,
        )


class RaisingModel:
    """A model server that always fails with the given safe error code."""

    def __init__(self, code: str) -> None:
        self.code = code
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
        raise OllamaError(self.code)


class FailingStorage(LocalDocumentStorage):
    """Pretends the disk is broken."""

    def read_bytes(self, storage_key: str) -> bytes:
        raise OSError("disk error secret-path")


def classification(document_type: str) -> str:
    return json.dumps({"document_type": document_type})


def answer(value: str | None, quote: str | None, page: int | None = 1) -> dict[str, Any]:
    return {"value": value, "quote": quote, "page": page}


def insurance_answers(**overrides: Any) -> str:
    answers: dict[str, Any] = {
        "policy_number": answer("POL-2027-0042", "Policy number: POL-2027-0042"),
        "provider_name": answer("Example Mutual Insurance", "Insurer: Example Mutual Insurance"),
        "coverage_start_date": answer("1 July 2026", "Coverage start date: 1 July 2026"),
        "coverage_end_date": answer("30 June 2027", "Policy expiry date: 30 June 2027"),
        "coverage_summary": answer(
            "Buildings and contents up to INR 5,000,000",
            "Coverage: Buildings and contents up to INR 5,000,000.",
        ),
    }
    answers.update(overrides)
    return json.dumps(answers)


@pytest.fixture
def ws(make_workspace: Callable[[str], Workspace]) -> Workspace:
    return make_workspace("ws-worker")


@pytest.fixture
def user(make_user: Callable[[str, Workspace, str], User], ws: Workspace) -> User:
    return make_user("worker-test@example.com", ws, "property_manager")


@pytest.fixture
def storage(tmp_path: Path) -> LocalDocumentStorage:
    return LocalDocumentStorage(tmp_path)


def seed(
    db: Session,
    storage: LocalDocumentStorage,
    ws: Workspace,
    user: User,
    data: bytes,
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
    model: ChatModel | None = None,
) -> bool:
    """Run one job. Without a model given, the fake model calls every document 'other'."""
    chosen = model if model is not None else ScriptedModel([classification("other")])
    return process_next_job(db, storage, chosen, WORKER, only_job_id=job.id)


def pages_of(db: Session, document: Document) -> list[DocumentPage]:
    return list(
        db.execute(
            select(DocumentPage)
            .where(DocumentPage.document_id == document.id)
            .order_by(DocumentPage.page_number)
        ).scalars()
    )


def runs_of(db: Session, document: Document) -> list[ExtractionRun]:
    return list(
        db.execute(
            select(ExtractionRun).where(ExtractionRun.document_id == document.id)
        ).scalars()
    )


def fields_of(db: Session, run: ExtractionRun) -> list[ExtractedField]:
    return list(
        db.execute(
            select(ExtractedField).where(ExtractedField.extraction_run_id == run.id)
        ).scalars()
    )


def test_text_pdf_is_read_page_by_page(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf(["Hello page one", "Second page text"]))

    assert run_job(db_session, storage, job) is True

    db_session.refresh(job)
    db_session.refresh(document)
    assert job.status == "succeeded"
    assert job.attempt_count == 1
    assert job.error_code is None
    assert document.status == "needs_review"  # a person always has the last word

    pages = pages_of(db_session, document)
    assert [p.page_number for p in pages] == [1, 2]
    assert "Hello page one" in pages[0].extracted_text
    assert "Second page text" in pages[1].extracted_text
    assert all(p.has_text for p in pages)
    assert all(p.workspace_id == ws.id for p in pages)


def test_a_pdf_with_no_text_needs_ocr_and_is_not_called_a_success(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf([None, None]))

    run_job(db_session, storage, job)

    db_session.refresh(document)
    assert document.status == "ocr_required"
    pages = pages_of(db_session, document)
    assert len(pages) == 2
    assert not any(p.has_text for p in pages)


def test_a_mixed_pdf_keeps_going_and_marks_the_empty_page(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf(["Has text", None]))

    run_job(db_session, storage, job)

    db_session.refresh(document)
    assert document.status == "needs_review"
    first, second = pages_of(db_session, document)
    assert first.has_text is True
    assert second.has_text is False


def test_a_damaged_pdf_fails_immediately_without_retrying(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, b"%PDF-1.4 this is not really a pdf")

    run_job(db_session, storage, job)

    db_session.refresh(job)
    db_session.refresh(document)
    assert job.status == "failed"
    assert job.attempt_count == 1
    assert job.error_code == "PDF_UNREADABLE"
    assert document.status == "failed"
    assert pages_of(db_session, document) == []


def test_a_missing_file_fails_immediately(
    db_session: Session,
    storage: LocalDocumentStorage,
    tmp_path: Path,
    ws: Workspace,
    user: User,
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf(["x"]))
    (tmp_path / document.storage_key).unlink()

    run_job(db_session, storage, job)

    db_session.refresh(job)
    assert job.status == "failed"
    assert job.error_code == "STORAGE_MISSING"


def test_a_pdf_with_too_many_pages_is_refused(
    db_session: Session,
    storage: LocalDocumentStorage,
    monkeypatch: pytest.MonkeyPatch,
    ws: Workspace,
    user: User,
) -> None:
    monkeypatch.setattr(settings, "max_pdf_pages", 2)
    document, job = seed(db_session, storage, ws, user, make_pdf(["a", "b", "c"]))

    run_job(db_session, storage, job)

    db_session.refresh(job)
    assert job.status == "failed"
    assert job.error_code == "TOO_MANY_PAGES"
    assert pages_of(db_session, document) == []


def test_temporary_problems_are_retried_then_given_up_on(
    db_session: Session, tmp_path: Path, ws: Workspace, user: User
) -> None:
    broken = FailingStorage(tmp_path)
    document, job = seed(db_session, broken, ws, user, make_pdf(["x"]))

    run_job(db_session, broken, job)  # attempt 1
    db_session.refresh(job)
    db_session.refresh(document)
    assert job.status == "queued"
    assert job.attempt_count == 1
    assert job.error_code == "STORAGE_ERROR"
    assert job.available_at > datetime.now(UTC)  # it waits before the next try
    assert document.status == "queued"
    assert "secret" not in (job.error_summary or "")  # the raw error text is never stored

    for expected_attempt in (2, 3):
        job.available_at = datetime.now(UTC) - timedelta(seconds=1)
        db_session.flush()
        run_job(db_session, broken, job)
        db_session.refresh(job)
        assert job.attempt_count == expected_attempt

    db_session.refresh(document)
    assert job.status == "failed"
    assert document.status == "failed"


def test_an_unexpected_error_is_retried_and_its_message_is_not_stored(
    db_session: Session,
    storage: LocalDocumentStorage,
    monkeypatch: pytest.MonkeyPatch,
    ws: Workspace,
    user: User,
) -> None:
    def explode(data: bytes, max_pages: int) -> None:
        raise RuntimeError("boom with secret text")

    monkeypatch.setattr("app.jobs.worker.extract_pages", explode)
    _, job = seed(db_session, storage, ws, user, make_pdf(["x"]))

    run_job(db_session, storage, job)

    db_session.refresh(job)
    assert job.status == "queued"
    assert job.error_code == "UNEXPECTED"
    assert "secret" not in (job.error_summary or "")


def test_a_job_that_is_not_ready_yet_is_left_alone(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    _, job = seed(db_session, storage, ws, user, make_pdf(["x"]))
    job.available_at = datetime.now(UTC) + timedelta(hours=1)
    db_session.flush()

    assert run_job(db_session, storage, job) is False
    db_session.refresh(job)
    assert job.status == "queued"
    assert job.attempt_count == 0


def test_a_job_that_just_started_is_not_taken_by_another_worker(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    _, job = seed(db_session, storage, ws, user, make_pdf(["x"]))
    job.status = "running"
    job.locked_at = datetime.now(UTC)
    db_session.flush()

    assert run_job(db_session, storage, job) is False


def test_a_crashed_workers_job_is_picked_up_again(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    _, job = seed(db_session, storage, ws, user, make_pdf(["recovered text"]))
    job.status = "running"
    job.locked_at = datetime.now(UTC) - timedelta(hours=1)
    db_session.flush()

    assert run_job(db_session, storage, job) is True
    db_session.refresh(job)
    assert job.status == "succeeded"


def test_a_job_that_keeps_crashing_workers_is_given_up_on(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf(["x"]))
    job.status = "running"
    job.locked_at = datetime.now(UTC) - timedelta(hours=1)
    job.attempt_count = job.max_attempts
    db_session.flush()

    assert run_job(db_session, storage, job) is True
    db_session.refresh(job)
    db_session.refresh(document)
    assert job.status == "failed"
    assert job.error_code == "WORKER_CRASHED"
    assert document.status == "failed"


def test_running_a_job_again_replaces_pages_instead_of_duplicating_them(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf(["fresh text"]))
    db_session.add(
        DocumentPage(
            workspace_id=ws.id,
            document_id=document.id,
            page_number=5,
            extracted_text="left over from an earlier attempt",
            has_text=True,
        )
    )
    db_session.flush()

    run_job(db_session, storage, job)

    pages = pages_of(db_session, document)
    assert [p.page_number for p in pages] == [1]
    assert "fresh text" in pages[0].extracted_text


def test_an_empty_queue_returns_false(db_session: Session, storage: LocalDocumentStorage) -> None:
    result = process_next_job(
        db_session, storage, ScriptedModel([]), WORKER, only_job_id=uuid.uuid4()
    )
    assert result is False


def test_extraction_is_saved_as_a_run_with_pending_fields(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf([INSURANCE_TEXT]))
    model = ScriptedModel([classification("insurance_policy"), insurance_answers()])

    run_job(db_session, storage, job, model)

    db_session.refresh(job)
    db_session.refresh(document)
    assert model.calls == 2
    assert job.status == "succeeded"
    assert document.status == "needs_review"
    assert document.document_type == "insurance_policy"

    (run,) = runs_of(db_session, document)
    assert run.status == "succeeded"
    assert run.model_name == settings.ollama_chat_model
    assert run.prompt_version == PROMPT_VERSION
    assert run.raw_output is None  # raw model text is never kept
    assert run.validation_errors is None
    assert run.finished_at is not None

    fields = {field.field_key: field for field in fields_of(db_session, run)}
    assert set(fields) == {
        "policy_number",
        "provider_name",
        "coverage_start_date",
        "coverage_end_date",
        "coverage_summary",
    }
    assert all(field.review_status == "pending" for field in fields.values())
    assert all(field.workspace_id == ws.id for field in fields.values())

    end = fields["coverage_end_date"]
    assert end.value_json == {"raw": "30 June 2027"}
    assert end.normalised_value == "2027-06-30"
    assert end.page_number == 1
    assert end.evidence_quote == "Policy expiry date: 30 June 2027"
    assert end.problems == []


def test_a_field_the_model_made_up_is_saved_empty_with_a_problem_code(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf([INSURANCE_TEXT]))
    invented = answer("31 December 2027", "Policy expires on 31 December 2027")
    model = ScriptedModel(
        [classification("insurance_policy"), insurance_answers(coverage_end_date=invented)]
    )

    run_job(db_session, storage, job, model)

    (run,) = runs_of(db_session, document)
    fields = {field.field_key: field for field in fields_of(db_session, run)}
    end = fields["coverage_end_date"]
    assert end.value_json == {"raw": None}
    assert end.normalised_value is None
    assert end.page_number is None
    assert end.evidence_quote is None
    assert end.problems == ["EVIDENCE_REJECTED", "QUOTE_NOT_IN_DOCUMENT"]
    assert end.review_status == "pending"
    assert fields["policy_number"].normalised_value == "POL-2027-0042"  # the others are unaffected


def test_two_bad_model_replies_save_a_run_that_needs_review_with_empty_fields(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf([INSURANCE_TEXT]))
    model = ScriptedModel([classification("insurance_policy"), "garbage", "{}"])

    run_job(db_session, storage, job, model)

    db_session.refresh(document)
    assert model.calls == 3
    assert document.status == "needs_review"
    (run,) = runs_of(db_session, document)
    assert run.status == "needs_review"
    assert run.validation_errors == ["MODEL_OUTPUT_INVALID"]
    fields = fields_of(db_session, run)
    assert len(fields) == 5
    assert all(field.value_json == {"raw": None} for field in fields)
    assert all(field.problems == ["MODEL_OUTPUT_INVALID"] for field in fields)


def test_a_document_type_without_fields_saves_a_run_with_no_fields(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf([INSURANCE_TEXT]))
    model = ScriptedModel([classification("other")])

    run_job(db_session, storage, job, model)

    db_session.refresh(document)
    assert model.calls == 1
    assert document.document_type == "other"
    assert document.status == "needs_review"
    (run,) = runs_of(db_session, document)
    assert run.status == "succeeded"
    assert run.validation_errors == ["NO_FIELDS_FOR_TYPE"]
    assert fields_of(db_session, run) == []


def test_the_model_is_never_called_for_a_pdf_with_no_text(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf([None]))
    model = ScriptedModel([])

    run_job(db_session, storage, job, model)

    db_session.refresh(document)
    assert model.calls == 0
    assert document.status == "ocr_required"
    assert runs_of(db_session, document) == []


def test_a_model_that_is_down_is_retried_then_given_up_on_and_the_text_is_kept(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf(["Some readable text"]))
    model = RaisingModel("OLLAMA_UNAVAILABLE")

    run_job(db_session, storage, job, model)  # attempt 1
    db_session.refresh(job)
    db_session.refresh(document)
    assert job.status == "queued"
    assert job.attempt_count == 1
    assert job.error_code == "OLLAMA_UNAVAILABLE"
    assert job.available_at > datetime.now(UTC)
    assert document.status == "queued"
    assert len(pages_of(db_session, document)) == 1  # the extracted text survived
    assert runs_of(db_session, document) == []

    for expected_attempt in (2, 3):
        job.available_at = datetime.now(UTC) - timedelta(seconds=1)
        db_session.flush()
        run_job(db_session, storage, job, model)
        db_session.refresh(job)
        assert job.attempt_count == expected_attempt

    db_session.refresh(document)
    assert model.calls == 3
    assert job.status == "failed"
    assert document.status == "failed"
    assert job.error_summary == "The local AI model could not be reached."
    assert len(pages_of(db_session, document)) == 1


def test_a_reply_ollama_sends_that_we_cannot_understand_is_not_retried(
    db_session: Session, storage: LocalDocumentStorage, ws: Workspace, user: User
) -> None:
    document, job = seed(db_session, storage, ws, user, make_pdf(["Some readable text"]))
    model = RaisingModel("OLLAMA_BAD_RESPONSE")

    run_job(db_session, storage, job, model)

    db_session.refresh(job)
    db_session.refresh(document)
    assert model.calls == 1
    assert job.status == "failed"
    assert job.attempt_count == 1
    assert job.error_code == "OLLAMA_BAD_RESPONSE"
    assert document.status == "failed"