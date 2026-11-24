"""Turn the text of a document into checked, proposed fields using the local model.

Everything the model says is untrusted. A field is kept only if its quote is really in the
text the model was shown. Nothing here saves anything: persistence comes in the next step.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, ValidationError

from app.ai.ollama import ChatResult
from app.documents.evidence import verify_evidence
from app.documents.fields import FieldSpec, fields_for
from app.documents.normalise import normalise_value
from app.documents.prompts import (
    MAX_PROMPT_CHARS,
    RenderedDocument,
    classification_schema,
    classify_messages,
    extract_messages,
    extraction_schema,
    render_document,
)

NUM_CTX = 4096
CONTEXT_MARGIN = 64  # a prompt this close to the limit has probably been cut
REPAIR_MESSAGE = (
    "Your previous reply was not valid JSON for the required format. "
    "Reply again with valid JSON only."
)


class ChatModel(Protocol):
    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        schema: dict[str, Any] | None = None,
        think: bool | None = None,
        num_ctx: int = 4096,
        temperature: float = 0.0,
    ) -> ChatResult: ...


class _Classification(BaseModel):
    document_type: Literal[
        "lease",
        "insurance_policy",
        "compliance_certificate",
        "inspection_report",
        "other",
        "unknown",
    ]


class FieldAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")

    value: str | None = None
    quote: str | None = None
    page: int | None = None


@dataclass(frozen=True)
class FieldOutcome:
    key: str
    raw_value: str | None  # the text as written in the document, only if its evidence checked out
    normalised_value: str | None
    page_number: int | None
    quote: str | None
    problems: tuple[str, ...]  # stable codes, never document text


@dataclass(frozen=True)
class ExtractionOutcome:
    document_type: str
    fields: tuple[FieldOutcome, ...]
    notes: tuple[str, ...]


def parse_classification(content: str) -> str | None:
    try:
        data = json.loads(content)
    except ValueError:
        return None
    try:
        return _Classification.model_validate(data).document_type
    except ValidationError:
        return None


def parse_extraction(content: str, specs: tuple[FieldSpec, ...]) -> dict[str, FieldAnswer] | None:
    """Every requested field must be present as a {value, quote, page} object, or it is invalid."""
    try:
        data = json.loads(content)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    answers: dict[str, FieldAnswer] = {}
    for spec in specs:
        raw = data.get(spec.key)
        if raw is None:
            return None
        try:
            answers[spec.key] = FieldAnswer.model_validate(raw)
        except ValidationError:
            return None
    return answers


def _ask_json(
    model: ChatModel,
    messages: list[dict[str, str]],
    schema: dict[str, Any],
    is_valid: Callable[[str], bool],
    notes: list[str],
) -> str | None:
    """Ask once, and once more with a repair message. Returns the first reply that is valid."""
    attempt_messages = messages
    for _ in range(2):
        result = model.chat(attempt_messages, schema=schema, think=False, num_ctx=NUM_CTX)
        if result.prompt_tokens >= NUM_CTX - CONTEXT_MARGIN and "CONTEXT_LIMIT_HIT" not in notes:
            notes.append("CONTEXT_LIMIT_HIT")
        if is_valid(result.content):
            return result.content
        attempt_messages = [
            *messages,
            {"role": "assistant", "content": result.content[:1000]},
            {"role": "user", "content": REPAIR_MESSAGE},
        ]
    return None


def _classify(model: ChatModel, rendered: RenderedDocument, notes: list[str]) -> str:
    content = _ask_json(
        model,
        classify_messages(rendered),
        classification_schema(),
        lambda reply: parse_classification(reply) is not None,
        notes,
    )
    if content is None:
        notes.append("CLASSIFICATION_FAILED")
        return "unknown"  # unknown is the safe answer: we extract nothing we cannot place
    return parse_classification(content) or "unknown"


def _empty(spec: FieldSpec, *problems: str) -> FieldOutcome:
    return FieldOutcome(spec.key, None, None, None, None, problems)


def _evaluate(spec: FieldSpec, answer: FieldAnswer, pages: dict[int, str]) -> FieldOutcome:
    value = (answer.value or "").strip()
    if not value:
        return _empty(spec, "NOT_FOUND")

    check = verify_evidence(
        value=value, quote=answer.quote, claimed_page=answer.page, pages=pages
    )
    if not check.ok:
        # The model's value is dropped. An answer it cannot back up with the document is not shown.
        return _empty(spec, "EVIDENCE_REJECTED", *check.problems)

    normalised = normalise_value(spec.kind, value)
    problems = list(check.notes)
    if normalised is None:
        problems.append("NORMALISATION_FAILED")  # keep the raw text so a person can decide
    return FieldOutcome(
        key=spec.key,
        raw_value=value,
        normalised_value=normalised,
        page_number=check.page_number,
        quote=(answer.quote or "").strip(),
        problems=tuple(problems),
    )


def extract_document(
    model: ChatModel, pages: dict[int, str], max_chars: int = MAX_PROMPT_CHARS
) -> ExtractionOutcome:
    """pages maps a 1-based page number to that page's text."""
    rendered = render_document(pages, max_chars)
    if not rendered.pages:
        return ExtractionOutcome("unknown", (), ("NO_TEXT",))

    notes: list[str] = []
    if rendered.truncated:
        notes.append("TEXT_TRUNCATED")

    document_type = _classify(model, rendered, notes)
    specs = fields_for(document_type)
    if not specs:
        notes.append("NO_FIELDS_FOR_TYPE")
        return ExtractionOutcome(document_type, (), tuple(notes))

    content = _ask_json(
        model,
        extract_messages(document_type, specs, rendered),
        extraction_schema(specs),
        lambda reply: parse_extraction(reply, specs) is not None,
        notes,
    )
    answers = parse_extraction(content, specs) if content is not None else None
    if answers is None:
        notes.append("MODEL_OUTPUT_INVALID")
        empty = tuple(_empty(spec, "MODEL_OUTPUT_INVALID") for spec in specs)
        return ExtractionOutcome(document_type, empty, tuple(notes))

    fields = tuple(_evaluate(spec, answers[spec.key], rendered.pages) for spec in specs)
    return ExtractionOutcome(document_type, fields, tuple(notes))