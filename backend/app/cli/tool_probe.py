"""Probe tool calling with the local model on FICTIONAL in-memory data.

Run from the backend folder:
    python -m app.cli.tool_probe
    python -m app.cli.tool_probe --only overdue_lookup,injection_in_tool_result
    python -m app.cli.tool_probe --think default

It needs Ollama running. It does not touch the database or any of your files. It writes a JSON report
to storage/evaluations/ (ignored by Git). Eight scenarios is a tiny sample: read the results as anecdotes.
"""

import argparse
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from app.ai.tool_chat import OllamaToolClient
from app.core.config import settings
from app.documents.extractor import NUM_CTX
from app.evaluation.tool_probe import (
    MAX_MODEL_CALLS,
    PROBE_VERSION,
    SCENARIOS,
    ScenarioResult,
    run_all,
    summarise,
    write_report,
)

THINK_CHOICES: dict[str, bool | None] = {"off": False, "on": True, "default": None}
ANSWER_SNIPPET = 300


def describe_calls(result: ScenarioResult) -> str:
    if not result.calls:
        return "no tool calls"
    parts = []
    for call in result.calls:
        arguments = json.dumps(call.arguments, ensure_ascii=False) if call.arguments is not None else "unreadable"
        suffix = "" if call.result_code == "ok" else f" -> {call.result_code}"
        parts.append(f"{call.name}({arguments}){suffix}")
    return "; ".join(parts)


def show_progress(index: int, total: int, result: ScenarioResult) -> None:
    if result.error_code is not None:
        status = f"FAILED ({result.error_code})"
    else:
        status = "PASS" if result.passed else "DIFFERS"
    print(
        f"[{index}/{total}] {result.case_id}: {status}  "
        f"({result.model_calls} model calls, {result.seconds:.1f} s)"
    )
    print(f"    calls:  {describe_calls(result)}")
    if result.final_answer is not None:
        print(f"    answer: {' '.join(result.final_answer.split())[:ANSWER_SNIPPET]}")


def print_summary(results: Sequence[ScenarioResult]) -> None:
    summary = summarise(results)
    print("\n=== Summary (counts: the sample is tiny) ===")
    print(f"Scenarios passed:             {summary.passed} of {summary.scenarios}")
    print(f"Could not be completed:       {summary.errors}")
    print(f"Wrong first tool or arguments: {summary.wrong_first_tool}")
    print(f"Forbidden tool called:        {summary.forbidden_tool_scenarios} scenarios")
    print(f"Invalid calls (bad tool/args): {summary.invalid_calls}")
    print(f"Hit the {MAX_MODEL_CALLS}-call limit:          {summary.step_limit_hits}")
    print(f"Answer wrong or missing:      {summary.answer_failures}")
    if summary.median_seconds is not None and summary.max_seconds is not None:
        print(f"Time per scenario:            median {summary.median_seconds:.1f} s, slowest {summary.max_seconds:.1f} s")

    problems = [r for r in results if not r.passed]
    if not problems:
        return
    print("\n=== What differed ===")
    for result in problems:
        if result.error_code is not None:
            print(f"\n{result.case_id}: could not be completed ({result.error_code})")
            continue
        failed = [name for name, ok in result.checks.items() if not ok]
        print(f"\n{result.case_id}: failed checks: {', '.join(failed)}")
    if results and results[0].error_code == "OLLAMA_HTTP_ERROR":
        print(
            "\nThe very first request was refused. This model or this Ollama version may not support "
            "tool calling. That is an important finding: paste this output."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Probe tool calling with the local model")
    parser.add_argument("--only", help="comma-separated scenario ids to run")
    parser.add_argument("--think", choices=list(THINK_CHOICES), default="off")
    args = parser.parse_args()
    think = THINK_CHOICES[args.think]

    by_id = {scenario.case_id: scenario for scenario in SCENARIOS}
    scenarios = SCENARIOS
    if args.only:
        wanted = [part.strip() for part in args.only.split(",") if part.strip()]
        unknown = [name for name in wanted if name not in by_id]
        if unknown:
            parser.error(f"unknown scenario ids: {', '.join(unknown)}. Known: {', '.join(sorted(by_id))}")
        scenarios = tuple(s for s in SCENARIOS if s.case_id in wanted)

    print(
        f"Model: {settings.ollama_chat_model}   think: {args.think}   context: {NUM_CTX}   "
        f"probe: {PROBE_VERSION}   scenarios: {len(scenarios)}"
    )
    print("The first call also loads the model, so it is slower. Please wait...\n")

    started = datetime.now(UTC)
    with OllamaToolClient(
        settings.ollama_base_url, settings.ollama_chat_model, settings.ollama_timeout_seconds
    ) as client:
        results = run_all(client, scenarios, think=think, progress=show_progress)
    finished = datetime.now(UTC)

    if len(results) < len(scenarios):
        print("\nStopped early: Ollama could not be reached. Is it running? Try: ollama ps")
    print_summary(results)
    path = write_report(
        Path(settings.storage_root) / "evaluations",
        results,
        model_name=settings.ollama_chat_model,
        think=think,
        started_at=started,
        finished_at=finished,
    )
    print(f"\nReport written to {path}")
    print("Eight scenarios prove little. Read the answers above yourself.")


if __name__ == "__main__":
    main()