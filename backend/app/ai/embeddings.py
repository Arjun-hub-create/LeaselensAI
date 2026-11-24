"""Local text embeddings through Ollama (nomic-embed-text). Only the backend talks to Ollama."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import Any, Self

import httpx

from app.ai.ollama import OllamaError

# Nomic's task prefixes: documents and questions are embedded differently on purpose.
DOCUMENT_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "

# Measured on this laptop through /api/embed. The database column will be fixed to this size,
# so a model that returns any other length must be refused.
EMBEDDING_DIMENSIONS = 768

MAX_BATCH = 16


@dataclass(frozen=True)
class EmbedResult:
    vectors: list[list[float]]
    prompt_tokens: int | None  # None when Ollama did not report it. Includes the prefix tokens.
    total_seconds: float
    load_seconds: float


def _seconds(value: Any) -> float:
    """Ollama reports durations in nanoseconds."""
    try:
        return max(0.0, float(value or 0) / 1_000_000_000)
    except (TypeError, ValueError):
        return 0.0


def validate_vectors(raw: Any, expected_count: int, expected_dimensions: int) -> list[list[float]]:
    """Accept only exactly `expected_count` vectors of finite numbers, each of the expected length."""
    if not isinstance(raw, list) or len(raw) != expected_count:
        raise OllamaError("OLLAMA_BAD_RESPONSE")
    vectors: list[list[float]] = []
    for item in raw:
        if not isinstance(item, list) or not item:
            raise OllamaError("OLLAMA_BAD_RESPONSE")
        vector: list[float] = []
        for number in item:
            if isinstance(number, bool) or not isinstance(number, int | float):
                raise OllamaError("OLLAMA_BAD_RESPONSE")
            if not math.isfinite(number):
                raise OllamaError("OLLAMA_BAD_RESPONSE")
            vector.append(float(number))
        if len(vector) != expected_dimensions:
            raise OllamaError("EMBEDDING_DIMENSION_MISMATCH")
        vectors.append(vector)
    return vectors


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """1.0 means the same direction, 0.0 unrelated, -1.0 opposite."""
    if len(a) != len(b):
        raise ValueError("Vectors must have the same length.")
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        raise ValueError("Cannot compare a zero vector.")
    return dot / (norm_a * norm_b)


class OllamaEmbedder:
    def __init__(
        self,
        base_url: str,
        model: str,
        timeout_seconds: float,
        *,
        expected_dimensions: int = EMBEDDING_DIMENSIONS,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model = model
        self.expected_dimensions = expected_dimensions
        self._client = httpx.Client(base_url=base_url, timeout=timeout_seconds, transport=transport)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _embed_batch(self, inputs: list[str]) -> EmbedResult:
        # truncate=False: a text that is too long for the model is an error, not silently cut.
        body = {"model": self.model, "input": inputs, "truncate": False}
        try:
            response = self._client.post("/api/embed", json=body)
        except httpx.TimeoutException as error:
            raise OllamaError("OLLAMA_TIMEOUT") from error
        except httpx.HTTPError as error:
            raise OllamaError("OLLAMA_UNAVAILABLE") from error

        if response.status_code != 200:
            raise OllamaError("OLLAMA_HTTP_ERROR")  # the response body is deliberately not kept

        try:
            data = response.json()
            raw_vectors = data["embeddings"]
            tokens = data.get("prompt_eval_count")
            total = _seconds(data.get("total_duration"))
            load = _seconds(data.get("load_duration"))
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise OllamaError("OLLAMA_BAD_RESPONSE") from error

        vectors = validate_vectors(raw_vectors, len(inputs), self.expected_dimensions)
        prompt_tokens = tokens if isinstance(tokens, int) and not isinstance(tokens, bool) else None
        return EmbedResult(vectors, prompt_tokens, total, load)

    def embed_documents(self, texts: Sequence[str]) -> EmbedResult:
        """Embed passages for storage. The document prefix is added here."""
        if any(not text.strip() for text in texts):
            raise ValueError("Cannot embed empty text.")
        inputs = [DOCUMENT_PREFIX + text for text in texts]

        vectors: list[list[float]] = []
        tokens = 0
        tokens_known = True
        total = 0.0
        load = 0.0
        for start in range(0, len(inputs), MAX_BATCH):
            result = self._embed_batch(inputs[start : start + MAX_BATCH])
            vectors.extend(result.vectors)
            total += result.total_seconds
            load += result.load_seconds
            if result.prompt_tokens is None:
                tokens_known = False
            else:
                tokens += result.prompt_tokens
        return EmbedResult(vectors, tokens if tokens_known and inputs else None, total, load)

    def embed_query(self, text: str) -> list[float]:
        """Embed one question for searching. The query prefix is added here."""
        if not text.strip():
            raise ValueError("Cannot embed empty text.")
        return self._embed_batch([QUERY_PREFIX + text]).vectors[0]