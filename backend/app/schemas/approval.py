import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ApprovalStatus = Literal["pending", "approved", "rejected", "expired", "cancelled"]


class ApprovalOut(BaseModel):
    id: uuid.UUID
    action_type: str
    target_type: str
    target_id: uuid.UUID
    status: str
    requested_by_name: str | None
    decision_by_name: str | None
    decision_note: str | None
    decision_at: datetime | None
    created_at: datetime
    workflow_run_id: uuid.UUID | None
    payload: dict[str, Any]


class ApprovalList(BaseModel):
    items: list[ApprovalOut]
    total: int
    limit: int
    offset: int


class DecisionRequest(BaseModel):
    """What a client may send. The decider is always the signed-in user, never named here."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, min_length=1, max_length=1000)

    @model_validator(mode="after")
    def rejection_needs_a_reason(self) -> "DecisionRequest":
        if self.decision == "reject" and self.note is None:
            raise ValueError("A reason is required when rejecting.")
        return self