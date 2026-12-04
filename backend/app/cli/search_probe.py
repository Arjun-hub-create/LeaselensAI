"""Try a real search over the APPROVED documents in the demo workspace.

Run from the backend folder:  python -m app.cli.search_probe "When does the policy expire?"
It needs Ollama and the database. It prints file names and the start of each matching passage,
so only use it with fictional documents. There is no cut-off score: a good-looking score is not
proof that a passage answers the question.
"""

import argparse

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.ai.embeddings import OllamaEmbedder
from app.ai.ollama import OllamaError
from app.cli.seed import WORKSPACE_SLUG
from app.core.config import settings
from app.db.session import get_session_factory
from app.documents.search import search_chunks
from app.models import Workspace


def main() -> None:
    parser = argparse.ArgumentParser(description="Search the approved documents")
    parser.add_argument("question")
    parser.add_argument("--top", type=int, default=5)
    parser.add_argument("--workspace-slug", default=WORKSPACE_SLUG)
    args = parser.parse_args()

    try:
        with get_session_factory()() as db:
            workspace = db.execute(
                select(Workspace).where(Workspace.slug == args.workspace_slug)
            ).scalar_one_or_none()
            if workspace is None:
                print(f"The workspace '{args.workspace_slug}' does not exist.")
                return
            with OllamaEmbedder(
                settings.ollama_base_url,
                settings.ollama_embed_model,
                settings.ollama_timeout_seconds,
            ) as embedder:
                vector = embedder.embed_query(args.question)
            hits = search_chunks(
                db,
                workspace_id=workspace.id,
                query_vector=vector,
                embedding_model=settings.ollama_embed_model,
                top_k=args.top,
            )
    except OllamaError as error:
        print(f"FAILED: {error.code}")
        print("Is Ollama running? Check the tray icon, or run: ollama ps")
        return
    except (SQLAlchemyError, RuntimeError, ValueError) as error:
        print(f"FAILED ({type(error).__name__}). Is the database container running?")
        return
    except SystemExit:
        raise

    if not hits:
        print("No results. Only APPROVED documents with search chunks are searched.")
        print("Approve a reviewed document, then run: python -m app.cli.reindex")
        return

    print(f"Question: {args.question}\n")
    for rank, hit in enumerate(hits, start=1):
        snippet = " ".join(hit.text.split())[:160]
        pages = (
            f"page {hit.page_start}"
            if hit.page_start == hit.page_end
            else f"pages {hit.page_start}-{hit.page_end}"
        )
        print(f"{rank}. score {hit.score:.3f}  {hit.document_name}  {pages}")
        print(f"   {snippet}")
    print("\nThere is no cut-off score yet. Do not read these results as answers.")


if __name__ == "__main__":
    main()