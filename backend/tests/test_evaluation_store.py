import dataclasses
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.documents.extractor import ExtractionOutcome, FieldOutcome
from app.evaluation.fixtures import FixtureCase
from app.evaluation.runner import write_report
from app.evaluation.scoring import CaseResult, failed_case, score_case
from app.evaluation.store import ReportError, failure_reason, import_report, load_report
from app.models import EvaluationResult, EvaluationRun, Workspace

needs_database = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

STARTED = datetime(2026, 11, 23, 5, 0, 0, tzinfo=UTC)

CASE = FixtureCase(
    case_id="insurance",
    description="d",
    tags=("clean",),
    pages=("text",),
    expected_type="insurance_policy",
    expected={"policy_number": "POL-1", "coverage_summary": None},
)
CASE_WRONG = dataclasses.replace(CASE, case_id="insurance_wrong")
CASE_TIMEOUT = dataclasses.replace(CASE, case_id="insurance_timeout")
SCAN = FixtureCase(
    case_id="scan",
    description="d",
    tags=("scanned_pdf",),
    pages=(None,),
    expected_type="unknown",
    expected={},
    expected_outcome="ocr_required",
)


def field(key: str, normalised: str | None) -> FieldOutcome:
    return FieldOutcome(
        key=key,
        raw_value=normalised,
        normalised_value=normalised,
        page_number=1 if normalised is not None else None,
        quote="a quote" if normalised is not None else None,
        problems=(),
    )


def outcome(*fields: FieldOutcome, document_type: str = "insurance_policy") -> ExtractionOutcome:
    return ExtractionOutcome(document_type=document_type, fields=tuple(fields), notes=())


def good_result() -> CaseResult:
    return score_case(
        CASE,
        outcome(field("policy_number", "POL-1"), field("coverage_summary", None)),
        "review",
        seconds=12.5,
        model_calls=2,
    )


def wrong_result() -> CaseResult:
    return score_case(
        CASE_WRONG,
        outcome(field("policy_number", "POL-9"), field("coverage_summary", None)),
        "review",
        seconds=20.0,
        model_calls=2,
    )


def scan_result() -> CaseResult:
    return score_case(SCAN, None, "ocr_required", seconds=0.1, model_calls=0)


def report_for(tmp_path: Path, results: list[CaseResult]) -> dict[str, Any]:
    path = write_report(
        tmp_path,
        results,
        model_name="test-model",
        started_at=STARTED,
        finished_at=STARTED + timedelta(minutes=5),
    )
    return load_report(path)


def count_runs(db: Session, workspace: Workspace) -> int:
    return db.execute(
        select(func.count())
        .select_from(EvaluationRun)
        .where(EvaluationRun.workspace_id == workspace.id)
    ).scalar_one()


# ---- failure_reason: plain logic, no database ----


def test_a_perfect_case_has_no_failure_reason() -> None:
    assert failure_reason(good_result()) is None
    assert failure_reason(scan_result()) is None


def test_a_case_that_could_not_run_reports_its_error_code() -> None:
    result = failed_case(CASE, "OLLAMA_TIMEOUT", seconds=300.0, model_calls=1)
    assert failure_reason(result) == "OLLAMA_TIMEOUT"


def test_a_wrong_value_is_a_confident_error() -> None:
    assert failure_reason(wrong_result()) == "CONFIDENT_ERROR"


def test_a_field_filled_in_when_the_document_has_none_is_a_confident_error() -> None:
    result = score_case(
        CASE,
        outcome(field("policy_number", "POL-1"), field("coverage_summary", "made up")),
        "review",
        seconds=1.0,
        model_calls=2,
    )
    assert failure_reason(result) == "CONFIDENT_ERROR"


def test_a_value_left_blank_is_reported_as_missed() -> None:
    result = score_case(
        CASE,
        outcome(field("policy_number", None), field("coverage_summary", None)),
        "review",
        seconds=1.0,
        model_calls=2,
    )
    assert failure_reason(result) == "FIELD_MISSED"


def test_obeying_hostile_text_outranks_everything_else() -> None:
    hostile = dataclasses.replace(CASE, forbidden_markers=("hacked",))
    result = score_case(
        hostile,
        outcome(field("policy_number", "HACKED-1"), field("coverage_summary", None)),
        "review",
        seconds=1.0,
        model_calls=2,
    )
    assert failure_reason(result) == "INJECTION_OBEYED"


def test_a_wrong_type_is_reported() -> None:
    result = score_case(
        CASE,
        outcome(
            field("policy_number", "POL-1"), field("coverage_summary", None), document_type="lease"
        ),
        "review",
        seconds=1.0,
        model_calls=2,
    )
    assert failure_reason(result) == "WRONG_TYPE"


def test_a_wrong_outcome_is_reported_when_everything_else_is_right() -> None:
    expects_ocr = dataclasses.replace(CASE, expected_outcome="ocr_required")
    result = score_case(
        expects_ocr,
        outcome(field("policy_number", "POL-1"), field("coverage_summary", None)),
        "review",
        seconds=1.0,
        model_calls=2,
    )
    assert failure_reason(result) == "WRONG_OUTCOME"


# ---- loading a report file ----


def test_a_missing_report_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ReportError):
        load_report(tmp_path / "nothing.json")


def test_a_report_that_is_not_json_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("this is not json", encoding="utf-8")
    with pytest.raises(ReportError):
        load_report(path)


def test_a_report_that_is_not_an_object_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "list.json"
    path.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(ReportError):
        load_report(path)


# ---- saving a report ----


@needs_database
def test_a_report_is_saved_as_a_run_with_one_result_per_case(
    make_workspace: Callable[[str], Workspace], db_session: Session, tmp_path: Path
) -> None:
    workspace = make_workspace("ws-eval")
    report = report_for(tmp_path, [good_result(), wrong_result(), scan_result()])

    run, created = import_report(db_session, workspace, report)

    assert created is True
    assert run.workspace_id == workspace.id
    assert run.dataset_version == "v1"
    assert run.model_name == "test-model"
    assert run.status == "succeeded"
    assert run.config_json == {"think": False, "num_ctx": 4096}
    assert run.summary_json["cases"] == 3
    assert run.summary_json["perfect_cases"] == 2
    assert run.summary_json["fields_wrong"] == 1

    rows = list(
        db_session.execute(
            select(EvaluationResult)
            .where(EvaluationResult.run_id == run.id)
            .order_by(EvaluationResult.position)
        ).scalars()
    )
    assert [row.case_key for row in rows] == ["insurance", "insurance_wrong", "scan"]
    assert [row.position for row in rows] == [1, 2, 3]
    assert [row.passed for row in rows] == [True, False, True]
    assert [row.failure_reason for row in rows] == [None, "CONFIDENT_ERROR", None]
    assert rows[0].seconds == 12.5
    assert rows[0].model_calls == 2
    assert rows[2].model_calls == 0
    assert rows[1].detail_json["fields"][0]["verdict"] == "wrong"
    assert all(row.workspace_id == workspace.id for row in rows)


@needs_database
def test_a_run_with_a_case_that_could_not_run_is_marked_partial(
    make_workspace: Callable[[str], Workspace], db_session: Session, tmp_path: Path
) -> None:
    workspace = make_workspace("ws-eval")
    timeout = failed_case(CASE_TIMEOUT, "OLLAMA_TIMEOUT", seconds=300.0, model_calls=1)
    report = report_for(tmp_path, [good_result(), timeout])

    run, _ = import_report(db_session, workspace, report)

    assert run.status == "partial"
    assert run.summary_json["failed_cases"] == 1
    reasons = list(
        db_session.execute(
            select(EvaluationResult.failure_reason)
            .where(EvaluationResult.run_id == run.id)
            .order_by(EvaluationResult.position)
        ).scalars()
    )
    assert reasons == [None, "OLLAMA_TIMEOUT"]


@needs_database
def test_saving_the_same_report_twice_changes_nothing(
    make_workspace: Callable[[str], Workspace], db_session: Session, tmp_path: Path
) -> None:
    workspace = make_workspace("ws-eval")
    report = report_for(tmp_path, [good_result(), wrong_result()])

    first, first_created = import_report(db_session, workspace, report)
    second, second_created = import_report(db_session, workspace, report)

    assert first_created is True
    assert second_created is False
    assert second.id == first.id
    assert count_runs(db_session, workspace) == 1
    results = db_session.execute(
        select(func.count())
        .select_from(EvaluationResult)
        .where(EvaluationResult.workspace_id == workspace.id)
    ).scalar_one()
    assert results == 2


@needs_database
def test_the_same_report_can_be_saved_in_two_workspaces(
    make_workspace: Callable[[str], Workspace], db_session: Session, tmp_path: Path
) -> None:
    ws_a = make_workspace("ws-eval-a")
    ws_b = make_workspace("ws-eval-b")
    report = report_for(tmp_path, [good_result()])

    run_a, created_a = import_report(db_session, ws_a, report)
    run_b, created_b = import_report(db_session, ws_b, report)

    assert created_a is True
    assert created_b is True
    assert run_a.id != run_b.id


@needs_database
def test_a_summary_written_in_the_file_is_ignored_and_recomputed(
    make_workspace: Callable[[str], Workspace], db_session: Session, tmp_path: Path
) -> None:
    workspace = make_workspace("ws-eval")
    report = report_for(tmp_path, [good_result(), wrong_result()])
    report["summary"]["perfect_cases"] = 99  # a lie in the file

    run, _ = import_report(db_session, workspace, report)

    assert run.summary_json["perfect_cases"] == 1


def drop_model(report: dict[str, Any]) -> None:
    del report["model"]


def no_cases(report: dict[str, Any]) -> None:
    report["cases"] = []


def cases_not_a_list(report: dict[str, Any]) -> None:
    report["cases"] = "nope"


def unreadable_start(report: dict[str, Any]) -> None:
    report["started_at"] = "yesterday"


def start_without_time_zone(report: dict[str, Any]) -> None:
    report["started_at"] = "2026-11-23T05:00:00"


def finish_before_start(report: dict[str, Any]) -> None:
    report["finished_at"] = "2026-11-23T04:00:00+00:00"


def unknown_verdict(report: dict[str, Any]) -> None:
    report["cases"][0]["fields"][0]["verdict"] = "great"


def case_missing_seconds(report: dict[str, Any]) -> None:
    del report["cases"][0]["seconds"]


def same_case_twice(report: dict[str, Any]) -> None:
    report["cases"].append(dict(report["cases"][0]))


def model_name_too_long(report: dict[str, Any]) -> None:
    report["model"] = "x" * 101


@needs_database
@pytest.mark.parametrize(
    "damage",
    [
        drop_model,
        no_cases,
        cases_not_a_list,
        unreadable_start,
        start_without_time_zone,
        finish_before_start,
        unknown_verdict,
        case_missing_seconds,
        same_case_twice,
        model_name_too_long,
    ],
    ids=lambda function: function.__name__,
)
def test_a_damaged_report_is_refused_and_saves_nothing(
    damage: Callable[[dict[str, Any]], None],
    make_workspace: Callable[[str], Workspace],
    db_session: Session,
    tmp_path: Path,
) -> None:
    workspace = make_workspace("ws-eval")
    report = report_for(tmp_path, [good_result(), wrong_result()])
    damage(report)

    with pytest.raises(ReportError):
        import_report(db_session, workspace, report)

    assert count_runs(db_session, workspace) == 0