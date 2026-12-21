"""Run one agent tool against the demo data, as a demo user, through the real gate.

Run from the backend folder:
    python -m app.cli.run_agent_tool get_overdue_status --property PROP-002
    python -m app.cli.run_agent_tool get_approved_facts --property PROP-001
    python -m app.cli.run_agent_tool search_documents --query "When does the insurance expire?"
    python -m app.cli.run_agent_tool prepare_reminder_draft --property PROP-002
    python -m app.cli.run_agent_tool get_overdue_status --property PROP-002 --as-user viewer@northstar.example

It needs the database (and Ollama for search_documents). It records the call exactly as the agent will,
and prepare_reminder_draft saves a PENDING approval request. NOTHING IS EVER SENT. It prints document
text for search_documents, so only use it with fictional documents.
"""

import argparse
import json
from contextlib import nullcontext
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.agents.tools import TOOLS, ToolContext, execute_tool
from app.ai.embeddings import OllamaEmbedder
from app.cli.seed import WORKSPACE_SLUG
from app.core.config import settings
from app.db.session import get_session_factory
from app.models import AgentSession, User, Workspace, WorkspaceMembership

DEFAULT_USER = "manager@northstar.example"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one agent tool for the demo workspace")
    parser.add_argument("tool", choices=sorted(TOOLS))
    parser.add_argument("--property", dest="property_code", help="a property code, for example PROP-002")
    parser.add_argument("--query", help="a question, for search_documents")
    parser.add_argument("--as-user", default=DEFAULT_USER, help="which demo user to act as")
    args = parser.parse_args()

    arguments: dict[str, str] = {}
    if args.property_code:
        arguments["property_code"] = args.property_code
    if args.query:
        arguments["query"] = args.query

    try:
        with get_session_factory()() as db:
            workspace = db.execute(
                select(Workspace).where(Workspace.slug == WORKSPACE_SLUG)
            ).scalar_one_or_none()
            user = db.execute(select(User).where(User.email == args.as_user)).scalar_one_or_none()
            if workspace is None or user is None:
                print("The demo workspace or that user does not exist. Run the seed command first.")
                return
            role = db.execute(
                select(WorkspaceMembership.role).where(
                    WorkspaceMembership.workspace_id == workspace.id,
                    WorkspaceMembership.user_id == user.id,
                )
            ).scalar_one_or_none()
            if role is None:
                print("That user is not a member of the demo workspace.")
                return

            session = AgentSession(workspace_id=workspace.id, user_id=user.id, title="Terminal tool test")
            db.add(session)
            db.commit()

            with (
                OllamaEmbedder(
                    settings.ollama_base_url,
                    settings.ollama_embed_model,
                    settings.ollama_timeout_seconds,
                )
                if args.tool == "search_documents"
                else nullcontext()
            ) as embedder:
                result = execute_tool(
                    ToolContext(
                        db=db,
                        workspace_id=workspace.id,
                        user_id=user.id,
                        role=role,
                        session_id=session.id,
                        today=date.today(),
                        embedder=embedder,
                    ),
                    args.tool,
                    arguments,
                )

            print(f"Acting as: {args.as_user} ({role})")
            print(f"Tool:      {result.name}   arguments: {arguments}")
            print(f"Status:    {result.status}   code: {result.code}   call id: {result.call_id}\n")
            print(json.dumps(json.loads(result.text), indent=2, ensure_ascii=False))
            if result.name == "prepare_reminder_draft" and result.code == "ok":
                print("\nA pending approval request was saved. Nothing was sent.")
    except (SQLAlchemyError, RuntimeError) as error:
        print(f"FAILED ({type(error).__name__}). Is the database container running?")


if __name__ == "__main__":
    main()