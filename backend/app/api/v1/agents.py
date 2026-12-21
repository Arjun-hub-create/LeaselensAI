import uuid
from collections import defaultdict
from collections.abc import Iterator, Sequence
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select

from app.agents.loop import ToolChat
from app.agents.service import SessionBusy, SessionClosed, TurnRecord, process_message
from app.agents.tools import AGENT_ROLES
from app.ai.embeddings import OllamaEmbedder
from app.ai.tool_chat import OllamaToolClient
from app.api.deps import AuthContext, DbSession, require_roles
from app.core.config import settings
from app.documents.knowledge import QueryEmbedder
from app.models import AgentMessage, AgentSession, AgentToolCall
from app.schemas.agent import (
    MessageOut,
    SendMessageRequest,
    SessionDetail,
    SessionList,
    SessionOut,
    ToolCallOut,
    TurnOut,
)

router = APIRouter(prefix="/agents", tags=["agents"])

# Viewers cannot use the agent. require_roles also checks the CSRF header on unsafe methods.
AgentAuth = Annotated[AuthContext, Depends(require_roles(*sorted(AGENT_ROLES)))]

BUSY_MESSAGE = "The agent is still working on your previous message. Please wait for it to finish."


def today() -> date:
    """The server's local date. Tests replace this so results do not depend on the real date."""
    return date.today()


def get_agent_chat() -> Iterator[OllamaToolClient]:
    """FastAPI dependency. Tests replace this with a fake."""
    with OllamaToolClient(
        settings.ollama_base_url, settings.ollama_chat_model, settings.ollama_timeout_seconds
    ) as client:
        yield client


def get_agent_embedder() -> Iterator[OllamaEmbedder]:
    """FastAPI dependency. Tests replace this with a fake."""
    with OllamaEmbedder(
        settings.ollama_base_url, settings.ollama_embed_model, settings.ollama_timeout_seconds
    ) as embedder:
        yield embedder


def session_out(row: AgentSession) -> SessionOut:
    return SessionOut(
        id=row.id,
        title=row.title,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def tool_call_out(row: AgentToolCall) -> ToolCallOut:
    return ToolCallOut(
        id=row.id,
        tool_name=row.tool_name,
        status=row.status,
        error_code=row.error_code,
        arguments=row.arguments_json,
        result_summary=row.result_summary_json,
        approval_request_id=row.approval_request_id,
        started_at=row.started_at,
        finished_at=row.finished_at,
        duration_ms=max(0, int((row.finished_at - row.started_at).total_seconds() * 1000)),
    )


def message_out(row: AgentMessage, calls: Sequence[AgentToolCall]) -> MessageOut:
    return MessageOut(
        id=row.id,
        role=row.role,
        content=row.content,
        created_at=row.created_at,
        stop_reason=row.stop_reason,
        model_calls=row.model_calls,
        tool_call_count=row.tool_call_count,
        latency_ms=row.latency_ms,
        chat_model=row.chat_model,
        tool_calls=[tool_call_out(call) for call in calls],
    )


def owned_session(db: DbSession, ctx: AuthContext, session_id: uuid.UUID) -> AgentSession:
    """Only the signed-in user's own session in their own workspace. Anything else is 'not found'."""
    row = db.execute(
        select(AgentSession).where(
            AgentSession.id == session_id,
            AgentSession.workspace_id == ctx.workspace.id,
            AgentSession.user_id == ctx.user.id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent session not found.")
    return row


@router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def create_session(ctx: AgentAuth, db: DbSession) -> SessionOut:
    row = AgentSession(workspace_id=ctx.workspace.id, user_id=ctx.user.id)
    db.add(row)
    db.commit()
    db.refresh(row)
    return session_out(row)


@router.get("/sessions", response_model=SessionList)
def list_sessions(
    ctx: AgentAuth,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SessionList:
    where = (AgentSession.workspace_id == ctx.workspace.id, AgentSession.user_id == ctx.user.id)
    total = db.execute(select(func.count()).select_from(AgentSession).where(*where)).scalar_one()
    rows = db.execute(
        select(AgentSession)
        .where(*where)
        .order_by(AgentSession.updated_at.desc(), AgentSession.id)
        .limit(limit)
        .offset(offset)
    ).scalars()
    return SessionList(items=[session_out(row) for row in rows], total=total, limit=limit, offset=offset)


@router.get("/sessions/{session_id}", response_model=SessionDetail)
def get_session(session_id: uuid.UUID, ctx: AgentAuth, db: DbSession) -> SessionDetail:
    session = owned_session(db, ctx, session_id)
    messages = list(
        db.execute(
            select(AgentMessage)
            .where(AgentMessage.session_id == session.id, AgentMessage.workspace_id == ctx.workspace.id)
            .order_by(AgentMessage.created_at, AgentMessage.id)
        ).scalars()
    )
    calls_by_message: dict[uuid.UUID, list[AgentToolCall]] = defaultdict(list)
    for call in db.execute(
        select(AgentToolCall)
        .where(AgentToolCall.session_id == session.id, AgentToolCall.workspace_id == ctx.workspace.id)
        .order_by(AgentToolCall.started_at, AgentToolCall.id)
    ).scalars():
        if call.message_id is not None:
            calls_by_message[call.message_id].append(call)

    out: list[MessageOut] = []
    last_user_id: uuid.UUID | None = None
    for message in messages:
        if message.role == "user":
            last_user_id = message.id
            out.append(message_out(message, []))
        else:  # the reply carries the calls made for the user message just before it
            out.append(message_out(message, calls_by_message.get(last_user_id, []) if last_user_id else []))
    return SessionDetail(session=session_out(session), messages=out)


@router.post("/sessions/{session_id}/messages", response_model=TurnOut)
def send_message(
    session_id: uuid.UUID,
    body: SendMessageRequest,
    ctx: AgentAuth,
    db: DbSession,
    chat: Annotated[ToolChat, Depends(get_agent_chat)],
    embedder: Annotated[QueryEmbedder, Depends(get_agent_embedder)],
) -> TurnOut:
    owned_session(db, ctx, session_id)  # a 404 before anything is stored or run
    try:
        record: TurnRecord = process_message(
            db,
            session_id=session_id,
            workspace_id=ctx.workspace.id,
            user_id=ctx.user.id,
            role=ctx.role,
            text=body.content,
            chat=chat,
            embedder=embedder,
            today=today(),
        )
    except SessionBusy:
        raise HTTPException(status.HTTP_409_CONFLICT, BUSY_MESSAGE) from None
    except SessionClosed:
        raise HTTPException(status.HTTP_409_CONFLICT, "This conversation is closed.") from None
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent session not found.") from None

    return TurnOut(
        user_message=message_out(record.user_message, []),
        assistant_message=message_out(record.assistant_message, record.tool_calls),
    )