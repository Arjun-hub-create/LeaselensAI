"""A small client for the local Ollama server. Only the backend talks to Ollama."""

from dataclasses import dataclass
from types import TracebackType
from typing import Any, Self

import httpx


class OllamaError(Exception):
    """The code is safe to log and store. It never contains prompts, answers or document text."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ChatResult:
    content: str
    thinking: str | None
    total_seconds: float
    load_seconds: float
    prompt_tokens: int
    output_tokens: int
    tokens_per_second: float | None


def _seconds(value: Any) -> float:
    """Ollama reports durations in nanoseconds."""
    return float(value or 0) / 1_000_000_000


class OllamaClient:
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
        messages: list[dict[str, str]],
        *,
        schema: dict[str, Any] | None = None,
        think: bool | None = None,
        num_ctx: int = 4096,
        temperature: float = 0.0,
    ) -> ChatResult:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"num_ctx": num_ctx, "temperature": temperature},
        }
        if schema is not None:
            body["format"] = schema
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
            content = message["content"]
            if not isinstance(content, str):
                raise TypeError("content is not text")
            thinking = message.get("thinking")
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise OllamaError("OLLAMA_BAD_RESPONSE") from error

        eval_seconds = _seconds(data.get("eval_duration"))
        output_tokens = int(data.get("eval_count") or 0)
        return ChatResult(
            content=content,
            thinking=thinking if isinstance(thinking, str) and thinking else None,
            total_seconds=_seconds(data.get("total_duration")),
            load_seconds=_seconds(data.get("load_duration")),
            prompt_tokens=int(data.get("prompt_eval_count") or 0),
            output_tokens=output_tokens,
            tokens_per_second=output_tokens / eval_seconds if eval_seconds > 0 and output_tokens else None,
        )