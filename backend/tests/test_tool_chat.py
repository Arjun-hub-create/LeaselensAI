import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.ai.ollama import OllamaError
from app.ai.tool_chat import OllamaToolClient, parse_tool_calls

Handler = Callable[[httpx.Request], httpx.Response]
TOOLS = [{"type": "function", "function": {"name": "t", "description": "d", "parameters": {"type": "object"}}}]
MESSAGES = [{"role": "user", "content": "hello"}]


def make_client(handler: Handler) -> OllamaToolClient:
    return OllamaToolClient("http://ollama.test", "test-model", 5.0, transport=httpx.MockTransport(handler))


def replying(payload: Any, status: int = 200) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=payload)

    return handler


def raising(error: Exception) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error

    return handler


def message(**fields: Any) -> dict[str, Any]:
    return {"message": {"role": "assistant", "content": "", **fields}, "prompt_eval_count": 120, "eval_count": 15,
            "total_duration": 2_000_000_000, "load_duration": 500_000_000}


def test_the_request_carries_the_tools_and_the_settings() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=message(content="hi"))

    make_client(handler).chat(MESSAGES, TOOLS, think=False, num_ctx=2048, temperature=0.0)

    body = sent[0]
    assert body["model"] == "test-model"
    assert body["messages"] == MESSAGES
    assert body["tools"] == TOOLS
    assert body["stream"] is False
    assert body["think"] is False
    assert body["options"] == {"num_ctx": 2048, "temperature": 0.0}


def test_leaving_thinking_at_the_default_sends_no_think_setting() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=message(content="hi"))

    make_client(handler).chat(MESSAGES, TOOLS, think=None)

    assert "think" not in sent[0]


def test_a_plain_answer_has_no_tool_calls() -> None:
    result = make_client(replying(message(content="42"))).chat(MESSAGES, TOOLS)

    assert result.content == "42"
    assert result.tool_calls == ()
    assert result.assistant_message == {"role": "assistant", "content": "42"}
    assert result.prompt_tokens == 120
    assert result.output_tokens == 15
    assert result.total_seconds == 2.0
    assert result.load_seconds == 0.5


def test_a_tool_call_with_object_arguments_is_read() -> None:
    payload = message(tool_calls=[{"function": {"name": "get_overdue_status", "arguments": {"property_code": "PROP-002"}}}])

    result = make_client(replying(payload)).chat(MESSAGES, TOOLS)

    (call,) = result.tool_calls
    assert call.name == "get_overdue_status"
    assert call.arguments == {"property_code": "PROP-002"}
    assert result.content == ""
    assert result.assistant_message["tool_calls"] == [
        {"function": {"name": "get_overdue_status", "arguments": {"property_code": "PROP-002"}}}
    ]


def test_arguments_sent_as_json_text_are_read_too() -> None:
    calls = parse_tool_calls([{"function": {"name": "t", "arguments": '{"a": 1}'}}])

    assert calls[0].arguments == {"a": 1}


@pytest.mark.parametrize("arguments", ["not json", "[1, 2]", "42", 42, None])
def test_arguments_that_cannot_be_read_become_none_not_an_error(arguments: Any) -> None:
    (call,) = parse_tool_calls([{"function": {"name": "t", "arguments": arguments}}])

    assert call.arguments is None


def test_a_tool_call_without_arguments_has_empty_arguments() -> None:
    (call,) = parse_tool_calls([{"function": {"name": "t"}}])

    assert call.arguments == {}


def test_several_tool_calls_keep_their_order() -> None:
    calls = parse_tool_calls(
        [{"function": {"name": "a", "arguments": {}}}, {"function": {"name": "b", "arguments": {}}}]
    )

    assert [c.name for c in calls] == ["a", "b"]


@pytest.mark.parametrize(
    "raw",
    ["nope", {"function": {}}, [{"nothing": 1}], [{"function": {"name": ""}}], [{"function": {"name": 5}}], [None]],
)
def test_a_malformed_tool_call_list_is_refused(raw: Any) -> None:
    with pytest.raises((KeyError, TypeError, ValueError)):
        parse_tool_calls(raw)


@pytest.mark.parametrize(
    "payload",
    [
        {"nothing": "useful"},
        {"message": "text"},
        {"message": {"content": 5}},
        {"message": {"content": "", "tool_calls": "nope"}},
        {"message": {"content": "", "tool_calls": [{"function": {"name": 5}}]}},
    ],
)
def test_a_malformed_reply_is_reported_not_crashed_on(payload: Any) -> None:
    with pytest.raises(OllamaError) as info:
        make_client(replying(payload)).chat(MESSAGES, TOOLS)

    assert info.value.code == "OLLAMA_BAD_RESPONSE"


def test_a_reply_that_is_not_json_is_reported() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="this is not json")

    with pytest.raises(OllamaError) as info:
        make_client(handler).chat(MESSAGES, TOOLS)

    assert info.value.code == "OLLAMA_BAD_RESPONSE"


def test_an_error_response_never_leaks_its_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="secret internal details")

    with pytest.raises(OllamaError) as info:
        make_client(handler).chat(MESSAGES, TOOLS)

    assert info.value.code == "OLLAMA_HTTP_ERROR"
    assert "secret" not in str(info.value)


def test_an_unreachable_server_and_a_slow_server_give_safe_codes() -> None:
    with pytest.raises(OllamaError) as unreachable:
        make_client(raising(httpx.ConnectError("refused"))).chat(MESSAGES, TOOLS)
    with pytest.raises(OllamaError) as slow:
        make_client(raising(httpx.ReadTimeout("too slow"))).chat(MESSAGES, TOOLS)

    assert unreachable.value.code == "OLLAMA_UNAVAILABLE"
    assert slow.value.code == "OLLAMA_TIMEOUT"