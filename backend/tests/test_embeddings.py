import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.ai.embeddings import (
    DOCUMENT_PREFIX,
    MAX_BATCH,
    QUERY_PREFIX,
    OllamaEmbedder,
    cosine_similarity,
    validate_vectors,
)
from app.ai.ollama import OllamaError

Handler = Callable[[httpx.Request], httpx.Response]
DIMENSIONS = 3
VECTOR = [0.1, 0.2, 0.3]


def make_embedder(handler: Handler) -> OllamaEmbedder:
    return OllamaEmbedder(
        "http://ollama.test",
        "test-embed",
        5.0,
        expected_dimensions=DIMENSIONS,
        transport=httpx.MockTransport(handler),
    )


def recording(requests: list[dict[str, Any]], with_tokens: bool = True) -> Handler:
    """A fake server that records each request and answers one vector per input."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        body["path"] = request.url.path
        requests.append(body)
        payload: dict[str, Any] = {
            "embeddings": [VECTOR for _ in body["input"]],
            "total_duration": 2_000_000_000,
            "load_duration": 500_000_000,
        }
        if with_tokens:
            payload["prompt_eval_count"] = 5
        return httpx.Response(200, json=payload)

    return handler


def replying(response: httpx.Response) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        return response

    return handler


def raising(error: Exception) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error

    return handler


def test_documents_get_the_document_prefix_and_the_right_request() -> None:
    requests: list[dict[str, Any]] = []

    result = make_embedder(recording(requests)).embed_documents(["first text", "second text"])

    assert len(requests) == 1
    sent = requests[0]
    assert sent["path"] == "/api/embed"
    assert sent["model"] == "test-embed"
    assert sent["truncate"] is False
    assert sent["input"] == [f"{DOCUMENT_PREFIX}first text", f"{DOCUMENT_PREFIX}second text"]
    assert result.vectors == [VECTOR, VECTOR]
    assert result.prompt_tokens == 5
    assert result.total_seconds == 2.0
    assert result.load_seconds == 0.5


def test_a_question_gets_the_query_prefix() -> None:
    requests: list[dict[str, Any]] = []

    vector = make_embedder(recording(requests)).embed_query("when does it expire?")

    assert requests[0]["input"] == [f"{QUERY_PREFIX}when does it expire?"]
    assert vector == VECTOR


def test_many_texts_are_sent_in_batches_and_the_results_are_combined() -> None:
    requests: list[dict[str, Any]] = []
    texts = [f"text {i}" for i in range(MAX_BATCH + 4)]

    result = make_embedder(recording(requests)).embed_documents(texts)

    assert [len(r["input"]) for r in requests] == [MAX_BATCH, 4]
    assert len(result.vectors) == MAX_BATCH + 4
    assert result.prompt_tokens == 10  # 5 for each of the two requests
    assert result.total_seconds == 4.0


def test_a_missing_token_count_is_reported_as_unknown() -> None:
    requests: list[dict[str, Any]] = []

    result = make_embedder(recording(requests, with_tokens=False)).embed_documents(["text"])

    assert result.prompt_tokens is None


def test_an_empty_list_makes_no_request() -> None:
    requests: list[dict[str, Any]] = []

    result = make_embedder(recording(requests)).embed_documents([])

    assert requests == []
    assert result.vectors == []
    assert result.prompt_tokens is None


@pytest.mark.parametrize("blank", ["", "   ", "\n\t"])
def test_blank_text_is_refused_before_anything_is_sent(blank: str) -> None:
    requests: list[dict[str, Any]] = []
    embedder = make_embedder(recording(requests))

    with pytest.raises(ValueError, match="empty"):
        embedder.embed_documents(["fine text", blank])
    with pytest.raises(ValueError, match="empty"):
        embedder.embed_query(blank)

    assert requests == []


def test_a_vector_of_the_wrong_size_is_refused() -> None:
    wrong = httpx.Response(200, json={"embeddings": [[0.1, 0.2, 0.3, 0.4]]})

    with pytest.raises(OllamaError) as info:
        make_embedder(replying(wrong)).embed_documents(["text"])

    assert info.value.code == "EMBEDDING_DIMENSION_MISMATCH"


def test_a_different_number_of_vectors_than_texts_is_refused() -> None:
    one_vector = httpx.Response(200, json={"embeddings": [VECTOR]})

    with pytest.raises(OllamaError) as info:
        make_embedder(replying(one_vector)).embed_documents(["first", "second"])

    assert info.value.code == "OLLAMA_BAD_RESPONSE"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="this is not json"),
        httpx.Response(200, json={"nothing": "useful"}),
        httpx.Response(200, json=["a", "list"]),
        httpx.Response(200, json={"embeddings": "nope"}),
        httpx.Response(200, json={"embeddings": [[]]}),
        httpx.Response(200, json={"embeddings": [["a", "b", "c"]]}),
        httpx.Response(200, json={"embeddings": [[True, False, True]]}),
    ],
)
def test_a_malformed_reply_is_reported_not_crashed_on(response: httpx.Response) -> None:
    with pytest.raises(OllamaError) as info:
        make_embedder(replying(response)).embed_documents(["text"])

    assert info.value.code == "OLLAMA_BAD_RESPONSE"


def test_an_unreachable_server_gives_a_safe_error_code() -> None:
    embedder = make_embedder(raising(httpx.ConnectError("refused")))
    with pytest.raises(OllamaError) as info:
        embedder.embed_query("text")
    assert info.value.code == "OLLAMA_UNAVAILABLE"


def test_a_slow_server_gives_a_timeout_code() -> None:
    embedder = make_embedder(raising(httpx.ReadTimeout("too slow")))
    with pytest.raises(OllamaError) as info:
        embedder.embed_query("text")
    assert info.value.code == "OLLAMA_TIMEOUT"


def test_an_error_response_never_leaks_its_body() -> None:
    embedder = make_embedder(replying(httpx.Response(500, text="secret internal details")))

    with pytest.raises(OllamaError) as info:
        embedder.embed_query("text")

    assert info.value.code == "OLLAMA_HTTP_ERROR"
    assert "secret" not in str(info.value)


def test_whole_numbers_in_a_vector_are_accepted_and_become_floats() -> None:
    assert validate_vectors([[1, 2, 3]], 1, 3) == [[1.0, 2.0, 3.0]]


def test_cosine_similarity_of_simple_vectors() -> None:
    assert cosine_similarity([1, 2, 3], [1, 2, 3]) == pytest.approx(1.0)
    assert cosine_similarity([1, 0], [0, 1]) == pytest.approx(0.0)
    assert cosine_similarity([1, 0], [-1, 0]) == pytest.approx(-1.0)
    assert cosine_similarity([1, 2], [2, 4]) == pytest.approx(1.0)  # only direction matters


def test_cosine_similarity_refuses_impossible_input() -> None:
    with pytest.raises(ValueError, match="same length"):
        cosine_similarity([1, 2], [1, 2, 3])
    with pytest.raises(ValueError, match="zero"):
        cosine_similarity([0, 0], [1, 2])