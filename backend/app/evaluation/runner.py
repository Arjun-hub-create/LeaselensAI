"""Run fixtures through the same steps the worker takes, with the real model, and score them."""

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import pymupdf

from app.ai.ollama import ChatResult, OllamaError
from app.core.config import settings
from app.documents.extraction import ExtractionError, extract_pages
from app.documents.extractor import NUM_CTX, ChatModel, extract_document
from app.documents.prompts import PROMPT_VERSION
from app.evaluation.fixtures import DATASET_VERSION, FixtureCase
from app.evaluation.scoring import CaseResult, failed_case, score_case, summarise


def build_pdf(pages: Sequence[str | None]) -> bytes:
    """A real PDF. None means a page with no text at all, like a blank or scanned page."""
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text, fontsize=11)
    data = document.tobytes()
    document.close()
    return data


class CountingModel:
    """Passes every call to the real model and counts them."""

    def __init__(self, inner: ChatModel) -> None:
        self.inner = inner
        self.calls = 0

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        schema: dict[str, Any] | None = None,
        think: bool | None = None,
        num_ctx: int = 4096,
        temperature: float = 0.0,
    ) -> ChatResult:
        self.calls += 1
        return self.inner.chat(
            messages, schema=schema, think=think, num_ctx=num_ctx, temperature=temperature
        )


def run_case(model: ChatModel, case: FixtureCase) -> CaseResult:
    counting = CountingModel(model)
    started = time.perf_counter()
    try:
        pages = extract_pages(build_pdf(case.pages), settings.max_pdf_pages)
        if any(page.has_text for page in pages):
            outcome = extract_document(counting, {page.page_number: page.text for page in pages})
            actual_outcome = "review"
        else:
            outcome = None  # the worker never calls the model for a document with nothing to read
            actual_outcome = "ocr_required"
    except (ExtractionError, OllamaError) as error:
        return failed_case(
            case, error.code, seconds=time.perf_counter() - started, model_calls=counting.calls
        )
    return score_case(
        case,
        outcome,
        actual_outcome,
        seconds=time.perf_counter() - started,
        model_calls=counting.calls,
    )


def run_dataset(
    model: ChatModel,
    cases: Sequence[FixtureCase],
    progress: Callable[[int, int, CaseResult], None] | None = None,
) -> list[CaseResult]:
    results: list[CaseResult] = []
    for index, case in enumerate(cases, start=1):
        result = run_case(model, case)
        results.append(result)
        if progress is not None:
            progress(index, len(cases), result)
        if result.error_code == "OLLAMA_UNAVAILABLE":
            break  # there is no point trying the rest
    return results


def write_report(
    directory: Path,
    results: Sequence[CaseResult],
    *,
    model_name: str,
    started_at: datetime,
    finished_at: datetime,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    report = {
        "note": "Fictional fixtures only. A tiny sample: treat every number as anecdotal.",
        "dataset_version": DATASET_VERSION,
        "model": model_name,
        "prompt_version": PROMPT_VERSION,
        "think": False,
        "num_ctx": NUM_CTX,
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "summary": asdict(summarise(results)),
        "cases": [asdict(result) for result in results],
    }
    path = directory / f"eval-{started_at.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return path