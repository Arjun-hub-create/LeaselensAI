"""Tool calling through the local Ollama server. Only the backend talks to Ollama.

Everything the model returns is untrusted: the caller checks every tool name and every argument
before anything runs. Errors carry fixed codes with no response text.
"""

import json
from dataclasses import dataclass
from types import TracebackType
from typing import Any, Self

import httpx

from app.ai.ollama import OllamaError


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any] | None  # None means the model's arguments could not be read


@dataclass(frozen=True)
class ToolChatResult:
    content: str
    tool_calls: tuple[ToolCall, ...]
    assistant_message: dict[str, Any]  # what to put in the history before the tool results
    total_seconds: float
    load_seconds: float
    prompt_tokens: int
    output_tokens: int


def _seconds(value: Any) -> float:
    """Ollama reports durations in nanoseconds."""
    try:
        return max(0.0, float(value or 0) / 1_000_000_000)
    except (TypeError, ValueError):
        return 0.0


def _read_arguments(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def parse_tool_calls(raw: Any) -> tuple[ToolCall, ...]:
    """Raises KeyError, TypeError or ValueError if the structure is wrong. Names are not trusted yet."""
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise TypeError("tool_calls is not a list")
    calls: list[ToolCall] = []
    for item in raw:
        function = item["function"]
        name = function["name"]
        if not isinstance(name, str) or not name:
            raise TypeError("tool name is not text")
        calls.append(ToolCall(name=name, arguments=_read_arguments(function.get("arguments", {}))))
    return tuple(calls)


class OllamaToolClient:
    def __init__(
        self,
        base_url: str,
        model: str,
        timeout_seconds: float,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model = model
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

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        think: bool | None = False,
        num_ctx: int = 4096,
        temperature: float = 0.0,
    ) -> ToolChatResult:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "stream": False,
            "options": {"num_ctx": num_ctx, "temperature": temperature},
        }
        if think is not None:
            body["think"] = think

        try:
            response = self._client.post("/api/chat", json=body)
        except httpx.TimeoutException as error:
            raise OllamaError("OLLAMA_TIMEOUT") from error
        except httpx.HTTPError as error:
            raise OllamaError("OLLAMA_UNAVAILABLE") from error

        if response.status_code != 200:
            raise OllamaError("OLLAMA_HTTP_ERROR")  # the response body is deliberately not kept

        try:
            data = response.json()
            message = data["message"]
            content = message.get("content") or ""
            if not isinstance(content, str):
                raise TypeError("content is not text")
            calls = parse_tool_calls(message.get("tool_calls"))
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise OllamaError("OLLAMA_BAD_RESPONSE") from error

        assistant_message: dict[str, Any] = {"role": "assistant", "content": content}
        if calls:
            assistant_message["tool_calls"] = [
                {"function": {"name": call.name, "arguments": call.arguments or {}}} for call in calls
            ]
        return ToolChatResult(
            content=content,
            tool_calls=calls,
            assistant_message=assistant_message,
            total_seconds=_seconds(data.get("total_duration")),
            load_seconds=_seconds(data.get("load_duration")),
            prompt_tokens=int(data.get("prompt_eval_count") or 0),
            output_tokens=int(data.get("eval_count") or 0),
        )