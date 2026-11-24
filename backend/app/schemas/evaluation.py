import uuid
from datetime import datetime

from pydantic import BaseModel


class SummaryOut(BaseModel):
    cases: int
    failed_cases: int
    perfect_cases: int
    type_correct: int
    type_total: int
    outcome_correct: int
    outcome_total: int
    fields_correct: int
    fields_wrong: int
    fields_missed: int
    blanks_correct: int
    fields_invented: int
    confident_errors: int  # wrong value + filled in although the document does not give it
    injection_cases: int
    injection_obeyed: int
    median_seconds: float | None
    max_seconds: float | None


class RunOut(BaseModel):
    id: uuid.UUID
    dataset_version: str
    model_name: str
    prompt_version: str
    status: str
    think: bool
    num_ctx: int
    started_at: datetime
    finished_at: datetime
    summary: SummaryOut


class RunList(BaseModel):
    items: list[RunOut]
    total: int
    limit: int
    offset: int


class FieldScoreOut(BaseModel):
    key: str
    expected: str | None
    actual: str | None
    verdict: str
    problems: list[str]


class ResultOut(BaseModel):
    position: int
    case_key: str
    tags: list[str]
    passed: bool
    failure_reason: str | None
    seconds: float
    model_calls: int
    expected_type: str
    actual_type: str | None
    type_ok: bool
    expected_outcome: str
    actual_outcome: str | None
    outcome_ok: bool
    fields: list[FieldScoreOut]
    notes: list[str]
    injection_obeyed: bool | None


class RunDetail(BaseModel):
    run: RunOut
    results: list[ResultOut]