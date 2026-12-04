"""Chunk and embed documents that have page text but no search chunks yet.

Run from the backend folder:  python -m app.cli.reindex
New uploads are indexed by the worker. This is for documents processed before that existed.
Only documents that were read successfully (waiting for review, or approved) are indexed.
It needs Ollama running. It prints document ids and counts, never file names or text.
"""

import argparse

from sqlalchemy import exists, select
from sqlalchemy.exc import SQLAlchemyError

from app.ai.embeddings import OllamaEmbedder
from app.ai.ollama import OllamaError
from app.cli.seed import WORKSPACE_SLUG
from app.core.config import settings
from app.db.session import get_session_factory
from app.documents.indexing import index_document
from app.models import Document, DocumentChunk, DocumentPage, Workspace

INDEXABLE_STATUSES = ("needs_review", "approved")


def main() -> None:
    parser = argparse.ArgumentParser(description="Index documents that have no search chunks yet")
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

            documents = (
                db.execute(
                    select(Document).where(
                        Document.workspace_id == workspace.id,
                        Document.status.in_(INDEXABLE_STATUSES),
                        ~exists().where(DocumentChunk.document_id == Document.id),
                    )
                )
                .scalars()
                .all()
            )
            if not documents:
                print("Nothing to index: every readable document already has search chunks.")
                return

            print(f"Indexing {len(documents)} document(s). The model may need to load first...")
            with OllamaEmbedder(
                settings.ollama_base_url,
                settings.ollama_embed_model,
                settings.ollama_timeout_seconds,
            ) as embedder:
                for document in documents:
                    pages = {
                        page.page_number: page.extracted_text
                        for page in db.execute(
                            select(DocumentPage).where(
                                DocumentPage.document_id == document.id,
                                DocumentPage.workspace_id == workspace.id,
                            )
                        ).scalars()
                    }
                    saved = index_document(db, document, pages, embedder)
                    db.commit()
                    print(f"  document {document.id}: {saved} chunk(s)")
    except OllamaError as error:
        print(f"FAILED: {error.code}")
        print("Is Ollama running? Check the tray icon, or run: ollama ps")
    except (SQLAlchemyError, RuntimeError) as error:
        print(f"FAILED ({type(error).__name__}). Is the database container running?")


if __name__ == "__main__":
    main()