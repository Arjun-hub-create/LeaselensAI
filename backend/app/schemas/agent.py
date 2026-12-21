import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SessionOut(BaseModel):
    id: uuid.UUID
    title: str | None
    status: str
    created_at: datetime
    updated_at: datetime


class SessionList(BaseModel):
    items: list[SessionOut]
    total: int
    limit: int
    offset: int


class ToolCallOut(BaseModel):
    id: uuid.UUID
    tool_name: str
    status: str
    error_code: str | None
    arguments: dict[str, Any]
    result_summary: dict[str, Any]
    approval_request_id: uuid.UUID | None
    started_at: datetime
    finished_at: datetime
    duration_ms: int


class MessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    created_at: datetime
    stop_reason: str | None
    model_calls: int | None
    tool_call_count: int | None
    latency_ms: int | None
    chat_model: str | None
    tool_calls: list[ToolCallOut]  # on the agent's reply: the calls made to produce it


class SessionDetail(BaseModel):
    session: SessionOut
    messages: list[MessageOut]


class SendMessageRequest(BaseModel):
    """What a client may send. The workspace and user always come from the login, never from here."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    content: str = Field(min_length=3, max_length=2000)


class TurnOut(BaseModel):
    user_message: MessageOut
    assistant_message: MessageOut