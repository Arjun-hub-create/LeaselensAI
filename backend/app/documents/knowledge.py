"""Ask a question of the approved documents: embed it, search, answer, and keep a trace."""

import hashlib
import time
from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import settings
from app.documents.answering import (
    ANSWER_PROMPT_VERSION,
    AnswerOutcome,
    answer_question,
)
from app.documents.evidence import squash
from app.documents.extractor import ChatModel
from app.documents.search import search_chunks
from app.models import KnowledgeQuery


class QueryEmbedder(Protocol):
    model: str

    def embed_query(self, text: str) -> list[float]: ...


def question_hash(question: str) -> str:
    """The same question, however spaced or capitalised, gives the same hash."""
    return hashlib.sha256(squash(question).encode("utf-8")).hexdigest()


def ask_documents(
    db: Session,
    *,
    workspace_id: UUID,
    question: str,
    embedder: QueryEmbedder,
    chat: ChatModel,
    top_k: int = 6,
    property_id: UUID | None = None,
    document_ids: Sequence[UUID] | None = None,
) -> AnswerOutcome:
    """Raises OllamaError if the embedding or the model fails."""
    vector = embedder.embed_query(question)
    hits = search_chunks(
        db,
        workspace_id=workspace_id,
        query_vector=vector,
        embedding_model=embedder.model,
        top_k=top_k,
        property_id=property_id,
        document_ids=document_ids,
    )
    return answer_question(chat, question, hits)


def record_query(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    property_id: UUID | None,
    question: str,
    top_k: int,
    embed_model: str,
    outcome: AnswerOutcome | None,
    error_code: str | None,
    started: float,
) -> KnowledgeQuery:
    """Save the trace and commit. With no outcome, the attempt failed before an answer existed."""
    if outcome is None:
        status = "failed"
        answer: str | None = None
        notes: list[str] = []
        retrieved: list[str] = []
        cited: list[str] = []
        top_score: float | None = None
        code: str | None = error_code
    else:
        status = outcome.status
        answer = outcome.answer
        notes = list(outcome.notes)
        retrieved = [str(chunk_id) for chunk_id in outcome.retrieved_chunk_ids]
        cited = [str(citation.chunk_id) for citation in outcome.citations]
        top_score = outcome.top_score
        code = outcome.error_code

    row = KnowledgeQuery(
        workspace_id=workspace_id,
        user_id=user_id,
        property_id=property_id,
        question_hash=question_hash(question),
        question_text=question if settings.store_question_text else None,
        status=status,
        answer_text=answer,
        error_code=(code or "UNKNOWN") if status == "failed" else None,
        notes=notes,
        retrieved_chunk_ids=retrieved,
        cited_chunk_ids=cited,
        top_score=top_score,
        chat_model=settings.ollama_chat_model,
        embed_model=embed_model,
        prompt_version=ANSWER_PROMPT_VERSION,
        top_k=top_k,
        latency_ms=max(0, int((time.perf_counter() - started) * 1000)),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row