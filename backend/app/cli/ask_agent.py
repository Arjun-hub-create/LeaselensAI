"""Send one message to the real agent as a demo user, and print what it did.

Run from the backend folder:
    python -m app.cli.ask_agent "How much rent is overdue on PROP-002?"
    python -m app.cli.ask_agent "Prepare a reminder draft for PROP-002"
    python -m app.cli.ask_agent "Email the tenant of PROP-002" --as-user reviewer@northstar.example

It needs the database and Ollama. A turn can take several minutes on a CPU: please wait and do not
press keys. prepare_reminder_draft can save a PENDING approval request. NOTHING IS EVER SENT.
It prints document text if the agent searches documents, so only use it with fictional documents.
"""

import argparse
import json
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.agents.service import process_message
from app.ai.embeddings import OllamaEmbedder
from app.ai.tool_chat import OllamaToolClient
from app.cli.seed import WORKSPACE_SLUG
from app.core.config import settings
from app.db.session import get_session_factory
from app.models import AgentSession, User, Workspace, WorkspaceMembership

DEFAULT_USER = "manager@northstar.example"


def main() -> None:
    parser = argparse.ArgumentParser(description="Send one message to the agent")
    parser.add_argument("message")
    parser.add_argument("--as-user", default=DEFAULT_USER, help="which demo user to act as")
    args = parser.parse_args()

    print(f"Model: {settings.ollama_chat_model}. The model may need to load first. Please wait...\n")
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

            session = AgentSession(workspace_id=workspace.id, user_id=user.id)
            db.add(session)
            db.commit()

            with (
                OllamaToolClient(
                    settings.ollama_base_url, settings.ollama_chat_model, settings.ollama_timeout_seconds
                ) as chat,
                OllamaEmbedder(
                    settings.ollama_base_url, settings.ollama_embed_model, settings.ollama_timeout_seconds
                ) as embedder,
            ):
                turn = process_message(
                    db,
                    session_id=session.id,
                    workspace_id=workspace.id,
                    user_id=user.id,
                    role=role,
                    text=args.message,
                    chat=chat,
                    embedder=embedder,
                    today=date.today(),
                )

            reply = turn.assistant_message
            print(f"Acting as: {args.as_user} ({role})")
            print(f"You asked: {args.message}\n")
            print(f"Stopped because: {reply.stop_reason}   model calls: {reply.model_calls}   "
                  f"tool calls: {reply.tool_call_count}   time: {(reply.latency_ms or 0) / 1000:.1f} s\n")
            print("Tool trail:")
            if not turn.tool_calls:
                print("  (no tools were called)")
            for call in turn.tool_calls:
                arguments = json.dumps(call.arguments_json, ensure_ascii=False)
                extra = f" -> {call.error_code}" if call.error_code else ""
                print(f"  - {call.tool_name}({arguments}): {call.status}{extra}  {call.result_summary_json}")
            print(f"\nAgent: {reply.content}")
            if any(call.approval_request_id for call in turn.tool_calls):
                print("\nA pending approval request exists. Nothing was sent. See the Approvals page.")
    except (SQLAlchemyError, RuntimeError) as error:
        print(f"FAILED ({type(error).__name__}). Is the database container running?")


if __name__ == "__main__":
    main()