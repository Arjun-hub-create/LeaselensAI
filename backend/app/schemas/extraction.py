import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RunOut(BaseModel):
    id: uuid.UUID
    status: str
    model_name: str
    prompt_version: str
    notes: list[str]
    started_at: datetime
    finished_at: datetime | None


class FieldOut(BaseModel):
    id: uuid.UUID
    field_key: str
    label: str
    kind: str
    required: bool
    raw_value: str | None  # exactly what the model copied from the document
    corrected_value: str | None  # what a reviewer typed instead, if anything
    normalised_value: str | None  # the clean value after our plain-code rules
    page_number: int | None
    evidence_quote: str | None
    problems: list[str]
    review_status: str
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    review_note: str | None


class ExtractionOut(BaseModel):
    document_id: uuid.UUID
    document_type: str
    document_status: str
    run: RunOut | None
    fields: list[FieldOut]


class PageOut(BaseModel):
    page_number: int
    text: str
    has_text: bool


class PagesOut(BaseModel):
    items: list[PageOut]


class FieldDecision(BaseModel):
    """What a reviewer may do to one field. Unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: Literal["approve", "correct", "reject", "reset"]
    value: str | None = Field(default=None, max_length=2000)
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def check_parts(self) -> "FieldDecision":
        if self.action == "correct" and not self.value:
            raise ValueError("A corrected value is required.")
        if self.action == "reject" and not self.reason:
            raise ValueError("A reason is required to reject a field.")
        if self.action != "correct" and self.value is not None:
            raise ValueError("Only a correction takes a value.")
        if self.action != "reject" and self.reason is not None:
            raise ValueError("Only a rejection takes a reason.")
        return self


class DocumentRejection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(min_length=1, max_length=500)