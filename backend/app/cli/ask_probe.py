"""Ask a question of the APPROVED documents in the demo workspace, end to end.

Run from the backend folder:  python -m app.cli.ask_probe "When does policy POL-DEMO-2 expire?"
It needs Ollama and the database. It prints file names, quotes and snippets, so only use it with
fictional documents. It does not save a trace. A good-looking answer is not proof: read the quotes.
"""

import argparse
import time

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.ai.embeddings import OllamaEmbedder
from app.ai.ollama import OllamaClient, OllamaError
from app.cli.seed import WORKSPACE_SLUG
from app.core.config import settings
from app.db.session import get_session_factory
from app.documents.answering import ANSWER_PROMPT_VERSION
from app.documents.knowledge import ask_documents
from app.models import Workspace


def pages_text(start: int, end: int) -> str:
    return f"page {start}" if start == end else f"pages {start}-{end}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask the approved documents a question")
    parser.add_argument("question")
    parser.add_argument("--top", type=int, default=6)
    parser.add_argument("--workspace-slug", default=WORKSPACE_SLUG)
    args = parser.parse_args()

    print(f"Models: {settings.ollama_chat_model} + {settings.ollama_embed_model}   prompt: {ANSWER_PROMPT_VERSION}")
    print("The models may need to load first, so the first question is slower. Please wait...\n")

    try:
        with get_session_factory()() as db:
            workspace = db.execute(
                select(Workspace).where(Workspace.slug == args.workspace_slug)
            ).scalar_one_or_none()
            if workspace is None:
                print(f"The workspace '{args.workspace_slug}' does not exist.")
                return
            started = time.perf_counter()
            with (
                OllamaEmbedder(
                    settings.ollama_base_url,
                    settings.ollama_embed_model,
                    settings.ollama_timeout_seconds,
                ) as embedder,
                OllamaClient(
                    settings.ollama_base_url,
                    settings.ollama_chat_model,
                    settings.ollama_timeout_seconds,
                ) as chat,
            ):
                outcome = ask_documents(
                    db,
                    workspace_id=workspace.id,
                    question=args.question,
                    embedder=embedder,
                    chat=chat,
                    top_k=args.top,
                )
            seconds = time.perf_counter() - started
    except OllamaError as error:
        print(f"FAILED: {error.code}")
        print("Is Ollama running? Check the tray icon, or run: ollama ps")
        return
    except (SQLAlchemyError, RuntimeError, ValueError) as error:
        print(f"FAILED ({type(error).__name__}). Is the database container running?")
        return

    print(f"Question: {args.question}")
    print(f"Time:     {seconds:.1f} s")
    print(f"Status:   {outcome.status}")
    print(f"Notes:    {list(outcome.notes) or 'none'}")
    if outcome.error_code:
        print(f"Error:    {outcome.error_code}")
    print()

    if outcome.status == "answered":
        print(f"ANSWER: {outcome.answer}\n")
        print("CITATIONS (checked: each quote really appears on that page):")
        for citation in outcome.citations:
            print(f"  - {citation.document_name}, {pages_text(citation.page_start, citation.page_end)}")
            print(f"    \"{citation.quote}\"")
    elif outcome.status == "insufficient_evidence":
        print("The assistant says there is not enough evidence in the approved documents.")

    if outcome.sources:
        print("\nPassages the model was shown (the cited ones are marked):")
        for rank, source in enumerate(outcome.sources, start=1):
            mark = "CITED" if source.cited else "     "
            print(
                f"  {rank}. {mark} score {source.score:.3f}  {source.document_name}  "
                f"{pages_text(source.page_start, source.page_end)}"
            )
            print(f"       {source.snippet[:120]}")
    print("\nThe quote existing in the page does not prove it supports the answer. Read it.")


if __name__ == "__main__":
    main()