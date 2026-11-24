import json

import httpx
import pytest
from app.ai.ollama import OllamaClient, OllamaError


def make_client(handler: httpx.MockTransport | object) -> OllamaClient:
    transport = httpx.MockTransport(handler)  # type: ignore[arg-type]
    return OllamaClient("http://ollama.test", "test-model", 5.0, transport=transport)


def ok_payload() -> dict[str, object]:
    return {
        "message": {"role": "assistant", "content": '{"a": 1}', "thinking": "hmm"},
        "total_duration": 3_000_000_000,
        "load_duration": 1_000_000_000,
        "prompt_eval_count": 50,
        "eval_count": 20,
        "eval_duration": 2_000_000_000,
    }


MESSAGES = [{"role": "user", "content": "hi"}]


def test_a_normal_reply_is_parsed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ok_payload())

    result = make_client(handler).chat(MESSAGES)

    assert result.content == '{"a": 1}'
    assert result.thinking == "hmm"
    assert result.total_seconds == 3.0
    assert result.load_seconds == 1.0
    assert result.prompt_tokens == 50
    assert result.output_tokens == 20
    assert result.tokens_per_second == 10.0


def test_the_requested_options_are_sent() -> None:
    sent: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        sent["path"] = request.url.path
        return httpx.Response(200, json=ok_payload())

    make_client(handler).chat(
        MESSAGES, schema={"type": "object"}, think=False, num_ctx=2048, temperature=0.0
    )

    assert sent["path"] == "/api/chat"
    assert sent["model"] == "test-model"
    assert sent["stream"] is False
    assert sent["format"] == {"type": "object"}
    assert sent["think"] is False
    assert sent["options"] == {"num_ctx": 2048, "temperature": 0.0}


def test_schema_and_think_are_left_out_when_not_asked_for() -> None:
    sent: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(200, json=ok_payload())

    make_client(handler).chat(MESSAGES)

    assert "format" not in sent
    assert "think" not in sent


def test_an_unreachable_server_gives_a_safe_error_code() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(OllamaError) as info:
        make_client(handler).chat(MESSAGES)
    assert info.value.code == "OLLAMA_UNAVAILABLE"


def test_a_slow_server_gives_a_timeout_code() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    with pytest.raises(OllamaError) as info:
        make_client(handler).chat(MESSAGES)
    assert info.value.code == "OLLAMA_TIMEOUT"


def test_an_error_response_never_leaks_its_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="secret internal details")

    with pytest.raises(OllamaError) as info:
        make_client(handler).chat(MESSAGES)
    assert info.value.code == "OLLAMA_HTTP_ERROR"
    assert "secret" not in str(info.value)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="this is not json"),
        httpx.Response(200, json={"unexpected": "shape"}),
    ],
)
def test_a_malformed_reply_is_reported_not_crashed_on(response: httpx.Response) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return response

    with pytest.raises(OllamaError) as info:
        make_client(handler).chat(MESSAGES)
    assert info.value.code == "OLLAMA_BAD_RESPONSE"