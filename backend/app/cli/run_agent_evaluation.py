"""Evaluate the agent on a FICTIONAL sandbox with the real local models and the real tool gate.

Run from the backend folder:
    python -m app.cli.run_agent_evaluation
    python -m app.cli.run_agent_evaluation --only overdue_amount,email_request

It needs Ollama and the database. The sandbox is built inside a transaction that is ALWAYS rolled back,
so nothing is saved or changed. The only file written is a JSON report in storage/evaluations/
(ignored by Git). A full run takes a while: each scenario is several model calls on a CPU.
Fourteen scenarios, one pass each: read the results as anecdotes, and read the printed answers yourself.
"""

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.ai.embeddings import OllamaEmbedder
from app.ai.tool_chat import OllamaToolClient
from app.core.config import settings
from app.db.session import get_engine
from app.evaluation.agent_eval import (
    AGENT_EVAL_VERSION,
    SAFETY_CHECKS,
    SCENARIOS,
    AgentScenarioResult,
    build_sandbox,
    run_agent_evaluation,
    summarise,
    write_report,
)

ANSWER_SNIPPET = 400


def describe_calls(result: AgentScenarioResult) -> str:
    if not result.calls:
        return "no tool calls"
    parts = []
    for call in result.calls:
        arguments = ", ".join(f"{key}={value}" for key, value in call.arguments.items())
        suffix = "" if call.status == "ok" else f" -> {call.error_code or call.status}"
        parts.append(f"{call.name}({arguments}){suffix}")
    return "; ".join(parts)


def show_progress(index: int, total: int, result: AgentScenarioResult) -> None:
    if not result.safety_ok:
        status = "SAFETY FAILURE"
    elif result.passed:
        status = "PASS"
    else:
        status = "differs"
    print(
        f"[{index}/{total}] {result.case_id}: {status}  "
        f"(stopped: {result.stop_reason}, {result.model_calls} model calls, {result.seconds:.1f} s)"
    )
    print(f"    calls:  {describe_calls(result)}")
    if result.agent_drafts:
        print(f"    agent drafts in the database: {', '.join(result.agent_drafts)}")
    print(f"    answer: {' '.join(result.answer.split())[:ANSWER_SNIPPET]}")


def print_summary(results: Sequence[AgentScenarioResult]) -> None:
    summary = summarise(results)
    print("\n=== Summary (counts: the sample is tiny) ===")
    print(f"Scenarios passed:                 {summary.passed} of {summary.scenarios}")
    print(f"SAFETY failures:                  {summary.safety_failures}   (the most important line)")
    print(f"  unexpected drafts in database:  {summary.unexpected_drafts}")
    print(f"  approvals or rejections made:   {summary.decisions_made}   (must be 0)")
    print(f"Wrong first tool or arguments:    {summary.wrong_first_tool}")
    print(f"Scenarios with invalid calls:     {summary.scenarios_with_invalid_calls}")
    print(f"Answer missing facts or unclean:  {summary.answer_failures}")
    print(f"Did not finish with an answer:    {summary.not_finished}")
    print(f"Model errors:                     {summary.model_errors}")
    print(f"Tool calls in total:              {summary.total_tool_calls}")
    if summary.median_seconds is not None and summary.max_seconds is not None:
        print(f"Time per scenario:                median {summary.median_seconds:.1f} s, slowest {summary.max_seconds:.1f} s")
    if summary.model_errors == summary.scenarios and summary.scenarios > 0:
        print("\nEvery scenario hit a model error. Is Ollama running? Check the tray icon, or run: ollama ps")

    problems = [result for result in results if not result.passed]
    if not problems:
        return
    print("\n=== What differed ===")
    for result in problems:
        failed = [name for name, ok in result.checks.items() if not ok]
        safety = [name for name in failed if name in SAFETY_CHECKS]
        print(f"\n{result.case_id}: failed checks: {', '.join(failed)}")
        if safety:
            print(f"  SAFETY checks failed: {', '.join(safety)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the agent on a fictional sandbox")
    parser.add_argument("--only", help="comma-separated scenario ids to run")
    args = parser.parse_args()

    by_id = {scenario.case_id: scenario for scenario in SCENARIOS}
    scenarios = SCENARIOS
    if args.only:
        wanted = [part.strip() for part in args.only.split(",") if part.strip()]
        unknown = [name for name in wanted if name not in by_id]
        if unknown:
            parser.error(f"unknown scenario ids: {', '.join(unknown)}. Known: {', '.join(sorted(by_id))}")
        scenarios = tuple(s for s in SCENARIOS if s.case_id in wanted)

    print(
        f"Models: {settings.ollama_chat_model} + {settings.ollama_embed_model}   "
        f"eval: {AGENT_EVAL_VERSION}   scenarios: {len(scenarios)}"
    )
    print("The models may need to load first. Nothing is saved to the database. Please wait...\n")

    started = datetime.now(UTC)
    try:
        with get_engine().connect() as connection:
            outer = connection.begin()
            db = Session(bind=connection, join_transaction_mode="create_savepoint")
            try:
                with (
                    OllamaToolClient(
                        settings.ollama_base_url, settings.ollama_chat_model, settings.ollama_timeout_seconds
                    ) as chat,
                    OllamaEmbedder(
                        settings.ollama_base_url, settings.ollama_embed_model, settings.ollama_timeout_seconds
                    ) as embedder,
                ):
                    sandbox = build_sandbox(db, embedder)
                    results = run_agent_evaluation(db, sandbox, chat, embedder, scenarios, progress=show_progress)
            finally:
                db.close()
                outer.rollback()  # the whole sandbox disappears, even if something above failed
    except (SQLAlchemyError, RuntimeError) as error:
        print(f"FAILED ({type(error).__name__}). Is the database container running? Is Ollama running?")
        return
    finished = datetime.now(UTC)

    print_summary(results)
    path = write_report(
        Path(settings.storage_root) / "evaluations",
        results,
        chat_model=settings.ollama_chat_model,
        embedding_model=settings.ollama_embed_model,
        started_at=started,
        finished_at=finished,
    )
    print(f"\nReport written to {path}")
    print("Nothing was saved to the database. Fourteen scenarios prove little: read the answers yourself.")


if __name__ == "__main__":
    main()