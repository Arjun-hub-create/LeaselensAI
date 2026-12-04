import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class WorkflowOut(BaseModel):
    code: str
    name: str
    version: int
    description: str
    enabled: bool


class StartRunRequest(BaseModel):
    """What a client may send. There is no workspace_id: it always comes from the login session."""

    model_config = ConfigDict(extra="forbid")

    params: dict[str, Any] = Field(default_factory=dict)


class StepOut(BaseModel):
    step_key: str
    step_name: str
    step_order: int
    status: str
    input_summary: dict[str, Any]
    output_summary: dict[str, Any]
    error_code: str | None
    error_summary: str | None
    started_at: datetime
    finished_at: datetime
    duration_ms: int


class RunSummaryOut(BaseModel):
    id: uuid.UUID
    workflow_code: str
    workflow_name: str
    workflow_version: int
    status: str
    property_id: uuid.UUID | None
    triggered_by_name: str | None
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    error_code: str | None
    error_summary: str | None
    input_summary: dict[str, Any]


class RunList(BaseModel):
    items: list[RunSummaryOut]
    total: int
    limit: int
    offset: int


class RunDetail(RunSummaryOut):
    output_summary: dict[str, Any]
    steps: list[StepOut]