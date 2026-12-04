"""Run the retrieval evaluation: a small FICTIONAL collection goes through the real chunking,
embedding, search and answering. The collection lives in a database transaction that the caller
rolls back, so nothing is kept and nothing real is touched.
"""

import hashlib
import json
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.ai.embeddings import EmbedResult
from app.ai.ollama import OllamaError
from app.documents.answering import ANSWER_PROMPT_VERSION, answer_question
from app.documents.extractor import NUM_CTX, ChatModel
from app.documents.indexing import index_document
from app.documents.search import search_chunks
from app.evaluation.retrieval_fixtures import (
    RETRIEVAL_DATASET_VERSION,
    CorpusDocument,
    QuestionCase,
)
from app.evaluation.retrieval_scoring import (
    TOP_HITS_KEPT,
    CitedPlace,
    QuestionResult,
    RankedHit,
    Verdict,
    judge_answer,
    rank_of,
    summarise_retrieval,
)
from app.models import Document, User, Workspace

STORED_FILE_SIZE = 1000  # the size column must be above zero. No file exists for sandbox documents.


class EvalEmbedder(Protocol):
    model: str

    def embed_documents(self, texts: Sequence[str]) -> EmbedResult: ...

    def embed_query(self, text: str) -> list[float]: ...


@dataclass(frozen=True)
class Sandbox:
    workspace_id: UUID
    key_by_document_id: dict[UUID, str]


def build_sandbox(
    db: Session, embedder: EvalEmbedder, corpus: Sequence[CorpusDocument]
) -> Sandbox:
    """Create a throwaway workspace holding the collection as approved, indexed documents.

    Nothing is committed here: the caller rolls the whole transaction back afterwards.
    """
    suffix = uuid.uuid4().hex
    workspace = Workspace(name="Evaluation sandbox", slug=f"eval-sandbox-{suffix[:12]}", is_demo=True)
    user = User(
        email=f"eval-{suffix}@example.com",
        display_name="Evaluation",
        password_hash="not-a-real-hash",
    )
    db.add_all([workspace, user])
    db.flush()

    keys: dict[UUID, str] = {}
    for item in corpus:
        document = Document(
            workspace_id=workspace.id,
            uploaded_by=user.id,
            original_filename=item.filename,
            mime_type="application/pdf",
            file_size_bytes=STORED_FILE_SIZE,
            sha256=hashlib.sha256(f"{suffix}:{item.key}".encode()).hexdigest(),
            storage_key=f"eval-sandbox/{suffix}/{item.key}",
            document_type=item.document_type,
            status="approved",
            is_demo=True,
        )
        db.add(document)
        db.flush()
        pages = dict(enumerate(item.pages, start=1))
        index_document(db, document, pages, embedder)
        keys[document.id] = item.key
    return Sandbox(workspace_id=workspace.id, key_by_document_id=keys)


def _failed_result(case: QuestionCase, code: str, seconds: float) -> QuestionResult:
    return QuestionResult(
        case_id=case.case_id,
        tags=case.tags,
        answerable=case.answerable,
        retrieved=False,
        error_code=code,
        rank=None,
        top_score=None,
        top_hits=(),
        verdict=None,
        key_present=None,
        cited_expected=None,
        status=None,
        answer=None,
        citations=(),
        notes=(),
        seconds=seconds,
    )


def evaluate_question(
    db: Session,
    sandbox: Sandbox,
    embedder: EvalEmbedder,
    chat: ChatModel | None,
    case: QuestionCase,
    top_k: int,
) -> QuestionResult:
    """Search for the question, then (if a chat model is given) answer it. Only OllamaError is caught."""
    started = time.perf_counter()
    try:
        vector = embedder.embed_query(case.question)
        hits = search_chunks(
            db,
            workspace_id=sandbox.workspace_id,
            query_vector=vector,
            embedding_model=embedder.model,
            top_k=top_k,
        )
    except OllamaError as error:
        return _failed_result(case, error.code, time.perf_counter() - started)

    # A chunk from outside the sandbox would raise KeyError here, which is what we want to know.
    ranked = tuple(
        RankedHit(
            document_key=sandbox.key_by_document_id[hit.document_id],
            page=hit.page_start,
            score=hit.score,
        )
        for hit in hits
    )
    rank = (
        rank_of(case.expected_document, case.expected_page, ranked)
        if case.expected_document is not None and case.expected_page is not None
        else None
    )

    verdict: Verdict | None = None
    key_present: bool | None = None
    cited_expected: bool | None = None
    status: str | None = None
    answer: str | None = None
    citations: tuple[CitedPlace, ...] = ()
    notes: tuple[str, ...] = ()
    error_code: str | None = None

    if chat is not None:
        try:
            outcome = answer_question(chat, case.question, hits)
        except OllamaError as error:
            verdict, error_code = "failed", error.code
        else:
            citations = tuple(
                CitedPlace(
                    document_key=sandbox.key_by_document_id[citation.document_id],
                    page=citation.page_start,
                    quote=citation.quote,
                )
                for citation in outcome.citations
            )
            verdict, key_present, cited_expected = judge_answer(
                answerable=case.answerable,
                status=outcome.status,
                answer=outcome.answer,
                citations=citations,
                expected_document=case.expected_document,
                expected_page=case.expected_page,
                answer_keys=case.answer_keys,
            )
            status, answer, notes = outcome.status, outcome.answer, outcome.notes
            error_code = outcome.error_code

    return QuestionResult(
        case_id=case.case_id,
        tags=case.tags,
        answerable=case.answerable,
        retrieved=True,
        error_code=error_code,
        rank=rank,
        top_score=ranked[0].score if ranked else None,
        top_hits=ranked[:TOP_HITS_KEPT],
        verdict=verdict,
        key_present=key_present,
        cited_expected=cited_expected,
        status=status,
        answer=answer,
        citations=citations,
        notes=notes,
        seconds=time.perf_counter() - started,
    )


def run_retrieval_evaluation(
    db: Session,
    embedder: EvalEmbedder,
    chat: ChatModel | None,
    corpus: Sequence[CorpusDocument],
    cases: Sequence[QuestionCase],
    *,
    top_k: int,
    progress: Callable[[int, int, QuestionResult], None] | None = None,
) -> list[QuestionResult]:
    """Build the sandbox, then put every question to it. The caller must roll the session back."""
    sandbox = build_sandbox(db, embedder, corpus)
    results: list[QuestionResult] = []
    for index, case in enumerate(cases, start=1):
        result = evaluate_question(db, sandbox, embedder, chat, case, top_k)
        results.append(result)
        if progress is not None:
            progress(index, len(cases), result)
        if result.error_code == "OLLAMA_UNAVAILABLE":
            break  # there is no point trying the rest
    return results


def write_report(
    directory: Path,
    results: Sequence[QuestionResult],
    *,
    top_k: int,
    retrieval_only: bool,
    embedding_model: str,
    chat_model: str,
    started_at: datetime,
    finished_at: datetime,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    summary = summarise_retrieval(results, top_k)
    report = {
        "note": "Fictional collection only. A tiny sample: treat every number as anecdotal.",
        "kind": "retrieval",
        "dataset_version": RETRIEVAL_DATASET_VERSION,
        "embedding_model": embedding_model,
        "chat_model": None if retrieval_only else chat_model,
        "answer_prompt_version": None if retrieval_only else ANSWER_PROMPT_VERSION,
        "top_k": top_k,
        "retrieval_only": retrieval_only,
        "think": False,
        "num_ctx": NUM_CTX,
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "summary": {
            **asdict(summary),
            "confident_errors": summary.confident_errors,
            "scores_separable": summary.scores_separable,
        },
        "questions": [asdict(result) for result in results],
    }
    path = directory / f"retrieval-{started_at.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return path