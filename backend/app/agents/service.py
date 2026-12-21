"""Run one conversation turn inside a session: claim the session, store the messages, run the loop."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from app.agents.loop import (
    DEFAULT_LIMITS,
    AgentLimits,
    ToolChat,
    build_system_prompt,
    run_agent_turn,
)
from app.agents.tools import AGENT_PROMPT_VERSION
from app.core.config import settings
from app.documents.knowledge import QueryEmbedder
from app.models import AgentMessage, AgentSession, AgentToolCall, Property

STALE_AFTER = timedelta(minutes=20)  # a claim older than this belongs to a turn that most likely died
TITLE_CHARS = 60


class SessionBusy(Exception):
    """The agent is still working on this session's previous message."""


class SessionClosed(Exception):
    """The session was closed."""


@dataclass(frozen=True)
class TurnRecord:
    user_message: AgentMessage
    assistant_message: AgentMessage
    tool_calls: list[AgentToolCall]


def claim_session(db: Session, session_id: UUID, now: datetime) -> bool:
    """Atomically mark the session as working. Only one turn at a time may hold it."""
    result = db.execute(
        update(AgentSession)
        .where(
            AgentSession.id == session_id,
            or_(
                AgentSession.status == "active",
                and_(AgentSession.status == "working", AgentSession.updated_at < now - STALE_AFTER),
            ),
        )
        .values(status="working", updated_at=now)
    )
    db.commit()
    return result.rowcount == 1


def release_session(db: Session, session_id: UUID) -> None:
    db.execute(
        update(AgentSession)
        .where(AgentSession.id == session_id, AgentSession.status == "working")
        .values(status="active", updated_at=datetime.now(UTC))
    )
    db.commit()


def process_message(
    db: Session,
    *,
    session_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
    role: str,
    text: str,
    chat: ToolChat,
    embedder: QueryEmbedder | None,
    today,  # type: ignore[no-untyped-def]
    limits: AgentLimits = DEFAULT_LIMITS,
    clock: Callable[[], float] = time.monotonic,
) -> TurnRecord:
    """Run one turn. Raises LookupError, SessionClosed or SessionBusy before anything is stored."""
    session = db.execute(
        select(AgentSession).where(
            AgentSession.id == session_id,
            AgentSession.workspace_id == workspace_id,
            AgentSession.user_id == user_id,
        )
    ).scalar_one_or_none()
    if session is None:
        raise LookupError("session")
    if session.status == "closed":
        raise SessionClosed
    if not claim_session(db, session_id, datetime.now(UTC)):
        raise SessionBusy

    try:
        user_message = AgentMessage(
            workspace_id=workspace_id, session_id=session_id, role="user", content=text
        )
        db.add(user_message)
        db.flush()
        user_message_id = user_message.id
        fresh = db.get(AgentSession, session_id)
        if fresh is not None and fresh.title is None:
            fresh.title = text[:TITLE_CHARS]
        db.commit()

        earlier = list(
            db.execute(
                select(AgentMessage.role, AgentMessage.content)
                .where(
                    AgentMessage.session_id == session_id,
                    AgentMessage.workspace_id == workspace_id,
                    AgentMessage.id != user_message_id,
                )
                .order_by(AgentMessage.created_at.desc(), AgentMessage.id)
                .limit(limits.history_messages)
            ).all()
        )
        history = [(row.role, row.content) for row in reversed(earlier)]
        properties = [
            (row.property_code, row.name, row.status)
            for row in db.execute(
                select(Property.property_code, Property.name, Property.status)
                .where(Property.workspace_id == workspace_id)
                .order_by(Property.property_code)
                .limit(limits.max_properties_listed)
            ).all()
        ]

        result = run_agent_turn(
            db,
            workspace_id=workspace_id,
            user_id=user_id,
            role=role,
            session_id=session_id,
            user_message_id=user_message_id,
            system_prompt=build_system_prompt(properties),
            history=history,
            user_text=text,
            chat=chat,
            embedder=embedder,
            today=today,
            limits=limits,
            clock=clock,
        )

        assistant = AgentMessage(
            workspace_id=workspace_id,
            session_id=session_id,
            role="assistant",
            content=result.answer,
            stop_reason=result.stop_reason,
            model_calls=result.model_calls,
            tool_call_count=len(result.tool_results),
            latency_ms=max(0, int(result.seconds * 1000)),
            chat_model=settings.ollama_chat_model,
            prompt_version=AGENT_PROMPT_VERSION,
        )
        db.add(assistant)
        db.commit()
        release_session(db, session_id)
    except BaseException:
        db.rollback()
        release_session(db, session_id)
        raise

    tool_calls = list(
        db.execute(
            select(AgentToolCall)
            .where(AgentToolCall.message_id == user_message_id)
            .order_by(AgentToolCall.started_at, AgentToolCall.id)
        ).scalars()
    )
    db.refresh(assistant)
    refreshed_user = db.get(AgentMessage, user_message_id)
    if refreshed_user is None:
        raise RuntimeError("The user message disappeared.")
    return TurnRecord(user_message=refreshed_user, assistant_message=assistant, tool_calls=tool_calls)