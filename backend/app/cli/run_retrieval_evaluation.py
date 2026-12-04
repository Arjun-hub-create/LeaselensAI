"""Evaluate document search and answers on a small FICTIONAL collection, with the real local models.

Run from the backend folder:
    python -m app.cli.run_retrieval_evaluation --retrieval-only   search only: fast
    python -m app.cli.run_retrieval_evaluation                    search and answers: about a minute per question
    python -m app.cli.run_retrieval_evaluation --only parking_fee,greenwood_insurance_expiry

It needs Ollama and the database. The collection is built inside a transaction that is always
rolled back, so nothing is saved or deleted. The only file written is a JSON report in
storage/evaluations/ (ignored by Git). Seventeen questions is a tiny sample: read the counts as
anecdotes, not as accuracy.
"""

import argparse
from collections.abc import Sequence
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from app.ai.embeddings import OllamaEmbedder
from app.ai.ollama import OllamaClient, OllamaError
from app.core.config import settings
from app.db.session import get_session_factory
from app.documents.answering import ANSWER_PROMPT_VERSION
from app.evaluation.retrieval_fixtures import (
    CASES,
    CORPUS,
    RETRIEVAL_DATASET_VERSION,
    QuestionCase,
)
from app.evaluation.retrieval_runner import run_retrieval_evaluation, write_report
from app.evaluation.retrieval_scoring import (
    GOOD_VERDICTS,
    QuestionResult,
    needs_attention,
    summarise_retrieval,
)

VERDICT_TEXT = {
    "correct": "correct",
    "wrong": "WRONG",
    "abstained": "refused, although the documents have the answer",
    "correct_abstention": "correctly said there is not enough evidence",
    "answered_anyway": "ANSWERED, although the documents do not have it",
    "failed": "failed",
}


def show_progress(index: int, total: int, result: QuestionResult) -> None:
    if result.error_code is not None:
        status = f"FAILED ({result.error_code})"
    else:
        parts = []
        if result.answerable:
            parts.append(
                f"expected passage ranked #{result.rank}"
                if result.rank is not None
                else "expected passage NOT in the results"
            )
        else:
            parts.append("no answer expected")
        if result.verdict is not None:
            parts.append(f"answer {VERDICT_TEXT[result.verdict]}")
        status = ", ".join(parts)
    print(f"[{index}/{total}] {result.case_id}: {status}  ({result.seconds:.1f} s)")


def print_summary(
    results: Sequence[QuestionResult], cases: dict[str, QuestionCase], top_k: int
) -> None:
    summary = summarise_retrieval(results, top_k)
    print("\n=== Search (questions that have an answer in the documents) ===")
    print(
        f"Questions:                  {summary.answerable} answerable, "
        f"{summary.unanswerable} not answerable"
    )
    for k, count in summary.recall_at.items():
        label = "ranked first" if k == 1 else f"within the top {k}"
        print(f"Right passage {label}:".ljust(29) + f"{count} of {summary.retrieved_answerable}")
    if summary.mrr is not None:
        print(f"MRR:                        {summary.mrr:.3f}  (1.0 means the right passage is always first)")
    print(
        "Reminder: with only 14 passages, 'within the top 6' covers 43% of everything. "
        "Trust 'first' and MRR more."
    )

    print("\n=== Best search score per question (cosine similarity, not a probability) ===")
    if summary.answerable_top_min is not None and summary.answerable_top_max is not None:
        print(
            f"Questions WITH an answer:    {summary.answerable_top_min:.3f} "
            f"to {summary.answerable_top_max:.3f}"
        )
    if summary.unanswerable_top_min is not None and summary.unanswerable_top_max is not None:
        print(
            f"Questions with NO answer:    {summary.unanswerable_top_min:.3f} "
            f"to {summary.unanswerable_top_max:.3f}"
        )
    if summary.scores_separable is True:
        print("On this sample a cut-off would separate them. That says little about real documents.")
    elif summary.scores_separable is False:
        print(
            "The ranges OVERLAP: any single cut-off would refuse some answerable questions "
            "or let some through."
        )

    if summary.answers_run:
        print("\n=== Answers ===")
        print(f"Correct:                          {summary.correct} of {summary.answerable}")
        print(f"Refused although answerable:      {summary.abstained}")
        print(f"Wrong answer:                     {summary.wrong}")
        print(
            f"Correctly said 'not enough':      {summary.correct_abstentions} "
            f"of {summary.unanswerable}"
        )
        print(f"Answered although unanswerable:   {summary.answered_anyway}")
        print(
            f"Confident errors:                 {summary.confident_errors}  "
            "(wrong + answered although unanswerable)"
        )
    print(f"Questions that could not run:     {summary.failed}")
    if summary.median_seconds is not None and summary.max_seconds is not None:
        print(
            f"Time per question:                median {summary.median_seconds:.1f} s, "
            f"slowest {summary.max_seconds:.1f} s"
        )

    attention = [result for result in results if needs_attention(result)]
    if not attention:
        return
    print("\n=== Where it differed from the written answers ===")
    for result in attention:
        case = cases[result.case_id]
        print(f"\n{result.case_id}: {case.question}")
        if result.error_code is not None:
            print(f"  could not be completed: {result.error_code}")
        if case.answerable and result.retrieved:
            where = f"{case.expected_document}, page {case.expected_page}"
            found = (
                f"ranked #{result.rank}" if result.rank is not None else "was NOT in the results"
            )
            print(f"  search: the expected passage ({where}) {found}")
        if result.top_hits:
            matches = ", ".join(
                f"{hit.document_key} p{hit.page} ({hit.score:.2f})" for hit in result.top_hits
            )
            print(f"  best matches: {matches}")
        if result.verdict is not None and result.verdict not in GOOD_VERDICTS:
            print(f"  answer: {VERDICT_TEXT[result.verdict]}")
            if result.answer:
                print(f"  said: {result.answer}")
            for place in result.citations:
                print(f'  cited: {place.document_key} page {place.page}: "{place.quote}"')
            if result.key_present is False:
                print("  the expected words were not in the answer")
            if result.cited_expected is False:
                print("  the expected page was not cited")
        if result.notes:
            print(f"  notes: {list(result.notes)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate document search and answers")
    parser.add_argument("--retrieval-only", action="store_true", help="search only: no answers")
    parser.add_argument("--only", help="comma-separated question ids to run")
    parser.add_argument(
        "--top", type=int, default=6, help="passages to retrieve per question (1 to 10)"
    )
    args = parser.parse_args()
    if not 1 <= args.top <= 10:
        parser.error("--top must be between 1 and 10")

    by_id = {case.case_id: case for case in CASES}
    cases = CASES
    if args.only:
        wanted = [part.strip() for part in args.only.split(",") if part.strip()]
        unknown = [name for name in wanted if name not in by_id]
        if unknown:
            parser.error(f"unknown question ids: {', '.join(unknown)}. Known: {', '.join(sorted(by_id))}")
        cases = tuple(case for case in CASES if case.case_id in wanted)

    mode = "search only" if args.retrieval_only else "search and answers"
    print(
        f"Mode: {mode}   dataset: {RETRIEVAL_DATASET_VERSION}   questions: {len(cases)}   "
        f"passages per question: {args.top}"
    )
    if args.retrieval_only:
        print(f"Model: {settings.ollama_embed_model}")
    else:
        print(
            f"Models: {settings.ollama_embed_model} + {settings.ollama_chat_model}   "
            f"answer prompt: {ANSWER_PROMPT_VERSION}"
        )
    print("The models may need to load first, so the start is slower. Nothing is saved to the database.\n")

    started = datetime.now(UTC)
    try:
        with (
            OllamaEmbedder(
                settings.ollama_base_url,
                settings.ollama_embed_model,
                settings.ollama_timeout_seconds,
            ) as embedder,
            (
                nullcontext()
                if args.retrieval_only
                else OllamaClient(
                    settings.ollama_base_url,
                    settings.ollama_chat_model,
                    settings.ollama_timeout_seconds,
                )
            ) as chat,
            get_session_factory()() as db,
        ):
            try:
                results = run_retrieval_evaluation(
                    db, embedder, chat, CORPUS, cases, top_k=args.top, progress=show_progress
                )
            finally:
                db.rollback()  # the throwaway collection is never kept
    except OllamaError as error:
        print(f"FAILED: {error.code}")
        print("Is Ollama running? Check the tray icon, or run: ollama ps")
        return
    except (SQLAlchemyError, RuntimeError) as error:
        print(f"FAILED ({type(error).__name__}). Is the database container running?")
        return
    finished = datetime.now(UTC)

    if len(results) < len(cases):
        print("\nStopped early: Ollama could not be reached. Is it running? Try: ollama ps")
    print_summary(results, by_id, args.top)
    path = write_report(
        Path(settings.storage_root) / "evaluations",
        results,
        top_k=args.top,
        retrieval_only=args.retrieval_only,
        embedding_model=settings.ollama_embed_model,
        chat_model=settings.ollama_chat_model,
        started_at=started,
        finished_at=finished,
    )
    print(f"\nReport written to {path}")
    print("A small sample proves little. Read the counts as anecdotes, not as accuracy.")


if __name__ == "__main__":
    main()