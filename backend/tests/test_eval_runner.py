import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.ai.ollama import ChatResult, OllamaError
from app.evaluation.fixtures import FixtureCase
from app.evaluation.runner import run_case, run_dataset, write_report

PAGE = (
    "FIRE SAFETY CERTIFICATE\n"
    "Certificate reference: FS-TEST-1\n"
    "Date of issue: 1 January 2026\n"
    "Valid until: 31 December 2026"
)

SIMPLE = FixtureCase(
    case_id="simple",
    description="d",
    tags=("clean",),
    pages=(PAGE,),
    expected_type="compliance_certificate",
    expected={
        "record_type": "Fire safety certificate",
        "reference_number": "FS-TEST-1",
        "issued_at": "2026-01-01",
        "expires_at": "2026-12-31",
    },
)
SCAN = FixtureCase(
    case_id="scan",
    description="d",
    tags=("scanned_pdf",),
    pages=(None,),
    expected_type="unknown",
    expected={},
    expected_outcome="ocr_required",
)


def answer(value: str, quote: str) -> dict[str, Any]:
    return {"value": value, "quote": quote, "page": 1}


GOOD_REPLIES = [
    json.dumps({"document_type": "compliance_certificate"}),
    json.dumps(
        {
            "record_type": answer("FIRE SAFETY CERTIFICATE", "FIRE SAFETY CERTIFICATE"),
            "reference_number": answer("FS-TEST-1", "Certificate reference: FS-TEST-1"),
            "issued_at": answer("1 January 2026", "Date of issue: 1 January 2026"),
            "expires_at": answer("31 December 2026", "Valid until: 31 December 2026"),
        }
    ),
]


class ScriptedModel:
    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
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
        return ChatResult(
            content=self.replies.pop(0),
            thinking=None,
            total_seconds=0.0,
            load_seconds=0.0,
            prompt_tokens=100,
            output_tokens=10,
            tokens_per_second=None,
        )


class RaisingModel:
    def __init__(self, code: str) -> None:
        self.code = code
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
        raise OllamaError(self.code)


def test_a_document_the_model_reads_correctly_is_scored_perfect() -> None:
    model = ScriptedModel(list(GOOD_REPLIES))

    result = run_case(model, SIMPLE)

    assert model.calls == 2
    assert result.model_calls == 2
    assert result.error_code is None
    assert result.actual_outcome == "review"
    assert [f.verdict for f in result.fields] == ["correct"] * 4
    assert result.seconds >= 0


def test_a_blank_pdf_never_reaches_the_model() -> None:
    model = ScriptedModel([])

    result = run_case(model, SCAN)

    assert model.calls == 0
    assert result.actual_outcome == "ocr_required"
    assert result.outcome_ok is True
    assert result.type_ok is True


def test_a_model_error_is_recorded_not_raised() -> None:
    result = run_case(RaisingModel("OLLAMA_TIMEOUT"), SIMPLE)

    assert result.error_code == "OLLAMA_TIMEOUT"
    assert result.fields == ()
    assert result.model_calls == 1


def test_the_dataset_stops_early_when_ollama_cannot_be_reached() -> None:
    results = run_dataset(RaisingModel("OLLAMA_UNAVAILABLE"), [SIMPLE, SCAN])

    assert len(results) == 1
    assert results[0].error_code == "OLLAMA_UNAVAILABLE"


def test_the_dataset_carries_on_after_a_timeout() -> None:
    results = run_dataset(RaisingModel("OLLAMA_TIMEOUT"), [SIMPLE, SCAN])

    assert [r.case_id for r in results] == ["simple", "scan"]
    assert results[0].error_code == "OLLAMA_TIMEOUT"
    assert results[1].error_code is None  # the blank PDF needs no model


def test_progress_is_reported_for_every_case() -> None:
    seen: list[tuple[int, int, str]] = []

    run_dataset(
        ScriptedModel([]),
        [SCAN, SCAN],
        progress=lambda index, total, result: seen.append((index, total, result.case_id)),
    )

    assert seen == [(1, 2, "scan"), (2, 2, "scan")]


def test_the_report_is_valid_json_with_the_details_needed_to_compare_runs(tmp_path: Path) -> None:
    results = run_dataset(ScriptedModel(list(GOOD_REPLIES)), [SIMPLE])
    started = datetime(2026, 11, 17, 9, 30, 0, tzinfo=UTC)

    path = write_report(
        tmp_path / "reports",
        results,
        model_name="test-model",
        started_at=started,
        finished_at=started,
    )

    assert path.name == "eval-20261117-093000.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["model"] == "test-model"
    assert report["dataset_version"] == "v1"
    assert report["think"] is False
    assert report["summary"]["cases"] == 1
    assert report["summary"]["perfect_cases"] == 1
    assert report["cases"][0]["case_id"] == "simple"
    assert "anecdotal" in report["note"]