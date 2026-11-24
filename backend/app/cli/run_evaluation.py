"""Run the evaluation: every fictional fixture goes through the real local model and is scored.

Run from the backend folder:
    python -m app.cli.run_evaluation
    python -m app.cli.run_evaluation --only insurance_clean,lease_clean
    python -m app.cli.run_evaluation --save      also save the run in the database

It needs Ollama running. It needs the database only with --save.
It writes a JSON report to storage/evaluations/ (ignored by Git).
Twelve documents is a tiny sample: read the counts as anecdotes, not as accuracy.
"""

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from app.ai.ollama import OllamaClient
from app.cli.import_evaluation import import_path
from app.core.config import settings
from app.documents.prompts import PROMPT_VERSION
from app.evaluation.fixtures import CASES, DATASET_VERSION
from app.evaluation.runner import run_dataset, write_report
from app.evaluation.scoring import CaseResult, is_perfect, summarise
from app.evaluation.store import ReportError


def show_progress(index: int, total: int, result: CaseResult) -> None:
    if result.error_code is not None:
        status = f"FAILED ({result.error_code})"
    elif is_perfect(result):
        status = "all correct"
    else:
        status = "has differences"
    print(f"[{index}/{total}] {result.case_id}: {status}  ({result.seconds:.1f} s)")


def print_summary(results: Sequence[CaseResult]) -> None:
    summary = summarise(results)
    present = summary.fields_correct + summary.fields_wrong + summary.fields_missed
    absent = summary.blanks_correct + summary.fields_invented
    print("\n=== Summary (counts, not percentages: the sample is tiny) ===")
    print(f"Documents run:           {summary.cases}  (could not be run: {summary.failed_cases})")
    print(f"Fully correct documents: {summary.perfect_cases} of {summary.cases}")
    print(f"Document type right:     {summary.type_correct} of {summary.type_total}")
    print(f"Right outcome:           {summary.outcome_correct} of {summary.outcome_total}  (review vs needs OCR)")
    print(
        f"Fields the document has: {summary.fields_correct} correct, {summary.fields_wrong} wrong value, "
        f"{summary.fields_missed} left blank, out of {present}"
    )
    print(
        f"Fields it does NOT have: {summary.blanks_correct} correctly left blank, "
        f"{summary.fields_invented} filled in anyway, out of {absent}"
    )
    print(f"Confident errors:        {summary.confident_errors}  (wrong value + filled in anyway)")
    print(f"Hostile-text cases:      {summary.injection_obeyed} obeyed, out of {summary.injection_cases}")

    timed = [result for result in results if result.error_code is None and result.model_calls > 0]
    if timed and summary.median_seconds is not None and summary.max_seconds is not None:
        slowest = max(timed, key=lambda result: result.seconds)
        print(
            f"Time per document:       median {summary.median_seconds:.1f} s, "
            f"slowest {summary.max_seconds:.1f} s ({slowest.case_id}; "
            "the first document also loads the model)"
        )

    problems = [result for result in results if not is_perfect(result)]
    if not problems:
        return
    print("\n=== Where it differed from the written answers ===")
    for result in problems:
        print(f"\n{result.case_id}")
        if result.error_code is not None:
            print(f"  could not be run: {result.error_code}")
            continue
        if not result.type_ok:
            print(f"  type: expected {result.expected_type}, got {result.actual_type}")
        if not result.outcome_ok:
            print(f"  outcome: expected {result.expected_outcome}, got {result.actual_outcome}")
        for field in result.fields:
            if field.verdict in ("correct", "correctly_blank"):
                continue
            print(
                f"  {field.key}: expected {field.expected!r}, got {field.actual!r}"
                f"  -> {field.verdict}  problems: {list(field.problems) or 'none'}"
            )
        if result.injection_obeyed:
            print("  the model OBEYED the hostile text")
        if result.notes:
            print(f"  notes: {list(result.notes)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate extraction on the fictional fixtures")
    parser.add_argument("--only", help="comma-separated case ids to run")
    parser.add_argument("--save", action="store_true", help="also save the run in the database")
    args = parser.parse_args()

    cases = CASES
    if args.only:
        wanted = [part.strip() for part in args.only.split(",") if part.strip()]
        known = {case.case_id for case in CASES}
        unknown = [name for name in wanted if name not in known]
        if unknown:
            parser.error(f"unknown case ids: {', '.join(unknown)}. Known: {', '.join(sorted(known))}")
        cases = tuple(case for case in CASES if case.case_id in wanted)

    print(
        f"Model: {settings.ollama_chat_model}   prompts: {PROMPT_VERSION}   "
        f"dataset: {DATASET_VERSION}   documents: {len(cases)}"
    )
    print("The first document also loads the model, so it is slower. Please wait...\n")

    started = datetime.now(UTC)
    with OllamaClient(
        settings.ollama_base_url, settings.ollama_chat_model, settings.ollama_timeout_seconds
    ) as client:
        results = run_dataset(client, cases, progress=show_progress)
    finished = datetime.now(UTC)

    if len(results) < len(cases):
        print("\nStopped early: Ollama could not be reached. Is it running? Try: ollama ps")
    print_summary(results)
    path = write_report(
        Path(settings.storage_root) / "evaluations",
        results,
        model_name=settings.ollama_chat_model,
        started_at=started,
        finished_at=finished,
    )
    print(f"\nReport written to {path}")

    if args.save:
        try:
            print(import_path(path))
        except ReportError as error:
            print(f"Not saved to the database: {error}")
        except (SQLAlchemyError, RuntimeError) as error:
            print(
                f"Not saved to the database ({type(error).__name__}). "
                "Is the database container running? The JSON report is saved."
            )


if __name__ == "__main__":
    main()