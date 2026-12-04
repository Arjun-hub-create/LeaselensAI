"""Chunk a document's text, embed the chunks, and save them for search."""

from collections.abc import Sequence
from typing import Protocol

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbedResult
from app.ai.ollama import OllamaError
from app.documents.chunking import chunk_pages
from app.models import Document, DocumentChunk


class Embedder(Protocol):
    model: str

    def embed_documents(self, texts: Sequence[str]) -> EmbedResult: ...


def index_document(
    db: Session, document: Document, pages: dict[int, str], embedder: Embedder
) -> int:
    """Replace the document's chunks with fresh ones. Returns how many were saved.

    The embedding happens BEFORE anything is deleted, so if it fails the old chunks are untouched.
    This only adds to the session: the caller commits.
    """
    chunks = chunk_pages(pages)

    if not chunks:
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        return 0

    result = embedder.embed_documents([chunk.text for chunk in chunks])
    if len(result.vectors) != len(chunks):
        raise OllamaError("OLLAMA_BAD_RESPONSE")

    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    db.add_all(
        DocumentChunk(
            workspace_id=document.workspace_id,
            document_id=document.id,
            chunk_index=chunk.chunk_index,
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            chunk_text=chunk.text,
            token_count=chunk.estimated_tokens,
            embedding=vector,
            embedding_model=embedder.model,
        )
        for chunk, vector in zip(chunks, result.vectors, strict=True)
    )
    return len(chunks)