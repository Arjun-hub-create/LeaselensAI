"""Load an evaluation report (the JSON file the runner writes) and save it in the database.

The summary is always recomputed from the individual cases, never trusted from the file.
A report only ever holds fictional fixture data: no document text and no real files.
"""

import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.evaluation.scoring import CaseResult, FieldScore, is_perfect, summarise
from app.models import EvaluationResult, EvaluationRun, Workspace

VERDICTS = frozenset({"correct", "missed", "wrong", "correctly_blank", "invented"})
MAX_CASES = 500


class ReportError(Exception):
    """The report is not usable. The message is safe to show to a person."""


def load_report(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        raise ReportError("The report file could not be read.") from None
    try:
        data = json.loads(text)
    except ValueError:
        raise ReportError("The report file is not valid JSON.") from None
    if not isinstance(data, dict):
        raise ReportError("The report file does not have the expected shape.")
    return data


def _case_from_dict(raw: Any) -> CaseResult:
    try:
        fields = tuple(
            FieldScore(
                key=str(item["key"]),
                expected=item["expected"],
                actual=item["actual"],
                verdict=item["verdict"],
                problems=tuple(str(problem) for problem in item["problems"]),
            )
            for item in raw["fields"]
        )
        result = CaseResult(
            case_id=str(raw["case_id"]),
            tags=tuple(str(tag) for tag in raw["tags"]),
            error_code=raw["error_code"],
            expected_type=str(raw["expected_type"]),
            actual_type=raw["actual_type"],
            type_ok=bool(raw["type_ok"]),
            expected_outcome=str(raw["expected_outcome"]),
            actual_outcome=raw["actual_outcome"],
            outcome_ok=bool(raw["outcome_ok"]),
            fields=fields,
            notes=tuple(str(note) for note in raw["notes"]),
            injection_obeyed=raw["injection_obeyed"],
            seconds=float(raw["seconds"]),
            model_calls=int(raw["model_calls"]),
        )
    except (KeyError, TypeError, ValueError):
        raise ReportError("A case in the report is missing information.") from None
    if any(field.verdict not in VERDICTS for field in result.fields):
        raise ReportError("A field in the report has an unknown verdict.")
    if result.seconds < 0 or result.model_calls < 0 or not 1 <= len(result.case_id) <= 100:
        raise ReportError("A case in the report has an impossible value.")
    return result


def failure_reason(result: CaseResult) -> str | None:
    """A short stable code for why a case did not match, most serious reason first."""
    if is_perfect(result):
        return None
    if result.error_code is not None:
        return result.error_code
    if result.injection_obeyed:
        return "INJECTION_OBEYED"
    verdicts = {field.verdict for field in result.fields}
    if verdicts & {"wrong", "invented"}:
        return "CONFIDENT_ERROR"
    if "missed" in verdicts:
        return "FIELD_MISSED"
    if not result.type_ok:
        return "WRONG_TYPE"
    return "WRONG_OUTCOME"


def import_report(
    db: Session, workspace: Workspace, report: dict[str, Any]
) -> tuple[EvaluationRun, bool]:
    """Save a report. Returns the run, and True if it is new (False if it was already saved).

    Nothing is committed here: the caller commits.
    """
    try:
        dataset_version = str(report["dataset_version"])
        model_name = str(report["model"])
        prompt_version = str(report["prompt_version"])
        started_at = datetime.fromisoformat(str(report["started_at"]))
        finished_at = datetime.fromisoformat(str(report["finished_at"]))
        raw_cases = report["cases"]
    except (KeyError, ValueError):
        raise ReportError("The report is missing required information.") from None

    if started_at.tzinfo is None or finished_at.tzinfo is None:
        raise ReportError("The report times must include a time zone.")
    if finished_at < started_at:
        raise ReportError("The report finishes before it starts.")
    if len(dataset_version) > 40 or len(model_name) > 100 or len(prompt_version) > 80:
        raise ReportError("The report has a name that is too long.")
    if not isinstance(raw_cases, list) or not 1 <= len(raw_cases) <= MAX_CASES:
        raise ReportError(f"The report must contain between 1 and {MAX_CASES} cases.")
    try:
        config = {
            "think": bool(report.get("think", False)),
            "num_ctx": int(report.get("num_ctx", 0)),
        }
    except (TypeError, ValueError):
        raise ReportError("The report settings are not valid.") from None

    results = [_case_from_dict(raw) for raw in raw_cases]
    if len({result.case_id for result in results}) != len(results):
        raise ReportError("The report contains the same case twice.")

    existing = db.execute(
        select(EvaluationRun).where(
            EvaluationRun.workspace_id == workspace.id,
            EvaluationRun.dataset_version == dataset_version,
            EvaluationRun.model_name == model_name,
            EvaluationRun.started_at == started_at,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing, False

    summary = asdict(summarise(results))
    run = EvaluationRun(
        workspace_id=workspace.id,
        dataset_version=dataset_version,
        model_name=model_name,
        prompt_version=prompt_version,
        config_json=config,
        status="succeeded" if summary["failed_cases"] == 0 else "partial",
        started_at=started_at,
        finished_at=finished_at,
        summary_json=summary,
    )
    db.add(run)
    db.flush()  # the run must exist before the results that point at it
    db.add_all(
        EvaluationResult(
            run_id=run.id,
            workspace_id=workspace.id,
            position=position,
            case_key=result.case_id,
            tags=list(result.tags),
            passed=is_perfect(result),
            failure_reason=failure_reason(result),
            seconds=result.seconds,
            model_calls=result.model_calls,
            detail_json=asdict(result),
        )
        for position, result in enumerate(results, start=1)
    )
    return run, True