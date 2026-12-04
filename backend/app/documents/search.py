"""Find the chunks most similar to a question's embedding.

Everything is filtered BEFORE anything can reach a model: the caller's workspace, approved
documents only, and chunks made by the same embedding model as the question.
There is deliberately no minimum score. A cut-off must be calibrated on a labelled test set.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Float, and_, bindparam, select
from sqlalchemy.orm import Session

from app.ai.embeddings import EMBEDDING_DIMENSIONS
from app.db.vector import Vector
from app.models import Document, DocumentChunk

MAX_TOP_K = 50
SEARCHABLE_STATUS = "approved"


@dataclass(frozen=True)
class SearchHit:
    chunk_id: UUID
    document_id: UUID
    document_name: str
    property_id: UUID | None
    chunk_index: int
    page_start: int
    page_end: int
    text: str
    score: float  # cosine similarity: 1.0 is the same direction, 0.0 unrelated


def search_chunks(
    db: Session,
    *,
    workspace_id: UUID,
    query_vector: Sequence[float],
    embedding_model: str,
    top_k: int = 6,
    property_id: UUID | None = None,
    document_ids: Sequence[UUID] | None = None,
) -> list[SearchHit]:
    if not 1 <= top_k <= MAX_TOP_K:
        raise ValueError(f"top_k must be between 1 and {MAX_TOP_K}.")
    if document_ids is not None and len(document_ids) == 0:
        return []

    query = bindparam("query_vector", value=list(query_vector), type_=Vector(EMBEDDING_DIMENSIONS))
    distance = DocumentChunk.embedding.op("<=>", return_type=Float)(query)

    conditions = [
        DocumentChunk.workspace_id == workspace_id,
        Document.workspace_id == workspace_id,
        Document.status == SEARCHABLE_STATUS,
        DocumentChunk.embedding_model == embedding_model,
    ]
    if property_id is not None:
        conditions.append(Document.property_id == property_id)
    if document_ids is not None:
        conditions.append(Document.id.in_(list(document_ids)))

    rows = db.execute(
        select(
            DocumentChunk.id,
            DocumentChunk.document_id,
            Document.original_filename,
            Document.property_id,
            DocumentChunk.chunk_index,
            DocumentChunk.page_start,
            DocumentChunk.page_end,
            DocumentChunk.chunk_text,
            distance.label("distance"),
        )
        .join(
            Document,
            and_(
                Document.id == DocumentChunk.document_id,
                Document.workspace_id == DocumentChunk.workspace_id,
            ),
        )
        .where(*conditions)
        .order_by(distance, DocumentChunk.id)
        .limit(top_k)
    ).all()

    return [
        SearchHit(
            chunk_id=row.id,
            document_id=row.document_id,
            document_name=row.original_filename,
            property_id=row.property_id,
            chunk_index=row.chunk_index,
            page_start=row.page_start,
            page_end=row.page_end,
            text=row.chunk_text,
            score=1.0 - float(row.distance),
        )
        for row in rows
    ]