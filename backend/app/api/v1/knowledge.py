import time
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.ai.embeddings import OllamaEmbedder
from app.ai.ollama import OllamaClient, OllamaError
from app.api.deps import AuthContext, DbSession, require_roles
from app.core.config import settings
from app.documents.extractor import ChatModel
from app.documents.knowledge import QueryEmbedder, ask_documents, record_query
from app.models import Property
from app.schemas.knowledge import AskRequest, CitationOut, KnowledgeAnswer, SourceOut

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

# Every role may ask. require_roles also enforces the CSRF header on unsafe methods.
AskAuth = Annotated[
    AuthContext,
    Depends(require_roles("admin", "property_manager", "reviewer", "viewer")),
]

INSUFFICIENT_MESSAGE = "I could not find enough information in the approved documents to answer that."
DEFAULT_FAILURE = "The assistant could not answer right now. Please try again."
FAILURE_MESSAGES = {
    "OLLAMA_UNAVAILABLE": "The local AI model could not be reached. Check that Ollama is running.",
    "OLLAMA_TIMEOUT": "The local AI model took too long to answer. Please try again.",
    "CONTEXT_LIMIT_HIT": (
        "That question needed more text than the assistant can read at once. "
        "Try narrowing it to one property or document."
    ),
    "MODEL_OUTPUT_INVALID": "The assistant did not produce a usable answer. Try rephrasing the question.",
}


def get_embedder() -> Iterator[OllamaEmbedder]:
    """FastAPI dependency. Tests replace this with a fake."""
    with OllamaEmbedder(
        settings.ollama_base_url, settings.ollama_embed_model, settings.ollama_timeout_seconds
    ) as embedder:
        yield embedder


def get_chat_model() -> Iterator[OllamaClient]:
    """FastAPI dependency. Tests replace this with a fake."""
    with OllamaClient(
        settings.ollama_base_url, settings.ollama_chat_model, settings.ollama_timeout_seconds
    ) as client:
        yield client


@router.post("/query", response_model=KnowledgeAnswer)
def ask(
    body: AskRequest,
    ctx: AskAuth,
    db: DbSession,
    embedder: Annotated[QueryEmbedder, Depends(get_embedder)],
    chat: Annotated[ChatModel, Depends(get_chat_model)],
) -> KnowledgeAnswer:
    workspace_id = ctx.workspace.id
    user_id = ctx.user.id

    if body.property_id is not None:
        owned = db.execute(
            select(Property.id).where(
                Property.id == body.property_id,
                Property.workspace_id == workspace_id,
            )
        ).first()
        if owned is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Property not found.")

    started = time.perf_counter()
    try:
        outcome = ask_documents(
            db,
            workspace_id=workspace_id,
            question=body.question,
            embedder=embedder,
            chat=chat,
            top_k=body.top_k,
            property_id=body.property_id,
            document_ids=body.document_ids,
        )
    except OllamaError as error:
        record_query(
            db,
            workspace_id=workspace_id,
            user_id=user_id,
            property_id=body.property_id,
            question=body.question,
            top_k=body.top_k,
            embed_model=embedder.model,
            outcome=None,
            error_code=error.code,
            started=started,
        )
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, FAILURE_MESSAGES.get(error.code, DEFAULT_FAILURE)
        ) from None

    row = record_query(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        property_id=body.property_id,
        question=body.question,
        top_k=body.top_k,
        embed_model=embedder.model,
        outcome=outcome,
        error_code=None,
        started=started,
    )
    if outcome.status == "failed":
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            FAILURE_MESSAGES.get(outcome.error_code or "", DEFAULT_FAILURE),
        )

    return KnowledgeAnswer(
        query_id=row.id,
        status="answered" if outcome.status == "answered" else "insufficient_evidence",
        answer=outcome.answer,
        message=None if outcome.status == "answered" else INSUFFICIENT_MESSAGE,
        citations=[
            CitationOut(
                chunk_id=c.chunk_id,
                document_id=c.document_id,
                document_name=c.document_name,
                page_start=c.page_start,
                page_end=c.page_end,
                quote=c.quote,
            )
            for c in outcome.citations
        ],
        sources=[
            SourceOut(
                chunk_id=s.chunk_id,
                document_id=s.document_id,
                document_name=s.document_name,
                page_start=s.page_start,
                page_end=s.page_end,
                score=s.score,
                cited=s.cited,
                snippet=s.snippet,
            )
            for s in outcome.sources
        ],
        notes=list(outcome.notes),
        chat_model=row.chat_model,
        embed_model=row.embed_model,
        prompt_version=row.prompt_version,
        latency_ms=row.latency_ms,
    )