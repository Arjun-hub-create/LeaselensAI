import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class AskRequest(BaseModel):
    """What a client may send. There is no workspace_id: it always comes from the login session."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(min_length=3, max_length=500)
    property_id: uuid.UUID | None = None
    document_ids: Annotated[list[uuid.UUID], Field(max_length=20)] | None = None
    top_k: int = Field(default=6, ge=1, le=10)


class CitationOut(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_name: str
    page_start: int
    page_end: int
    quote: str


class SourceOut(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_name: str
    page_start: int
    page_end: int
    score: float  # cosine similarity: 1.0 is the same direction. Not a probability.
    cited: bool
    snippet: str


class KnowledgeAnswer(BaseModel):
    query_id: uuid.UUID
    status: Literal["answered", "insufficient_evidence"]
    answer: str | None
    message: str | None
    citations: list[CitationOut]
    sources: list[SourceOut]
    notes: list[str]
    chat_model: str
    embed_model: str
    prompt_version: str
    latency_ms: int