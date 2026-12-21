import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.loop import STOP_TEXT
from app.ai.ollama import OllamaError
from app.ai.tool_chat import ToolCall, ToolChatResult
from app.api.v1.agents import get_agent_chat, get_agent_embedder
from app.core.config import settings
from app.models import (
    AgentMessage,
    AgentSession,
    Property,
    PropertyLedgerEntry,
    User,
    Workspace,
)

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

TODAY = date(2026, 11, 16)
ADMIN_A = "a-admin@example.com"
MANAGER_A = "a-manager@example.com"
OTHER_MANAGER_A = "a-manager2@example.com"
REVIEWER_A = "a-reviewer@example.com"
VIEWER_A = "a-viewer@example.com"
MANAGER_B = "b-manager@example.com"
BASE = "/api/v1/agents"


class FakeEmbedder:
    model = "fake-embed"

    def embed_query(self, text: str) -> list[float]:
        return [0.0]


class ScriptedToolChat:
    def __init__(self) -> None:
        self.replies: list[ToolChatResult | Exception] = []

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        think: bool | None = False,
        num_ctx: int = 4096,
        temperature: float = 0.0,
    ) -> ToolChatResult:
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def calls_reply(*calls: tuple[str, dict[str, Any]]) -> ToolChatResult:
    return ToolChatResult(
        content="",
        tool_calls=tuple(ToolCall(n, a) for n, a in calls),
        assistant_message={"role": "assistant", "content": "", "tool_calls": []},
        total_seconds=0.0, load_seconds=0.0, prompt_tokens=300, output_tokens=10,
    )


def text_reply(text: str) -> ToolChatResult:
    return ToolChatResult(
        content=text, tool_calls=(), assistant_message={"role": "assistant", "content": text},
        total_seconds=0.0, load_seconds=0.0, prompt_tokens=300, output_tokens=10,
    )


@pytest.fixture
def chat(api_app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> ScriptedToolChat:
    """Replace the real model with a script. Nothing here talks to Ollama."""
    fake = ScriptedToolChat()
    api_app.dependency_overrides[get_agent_chat] = lambda: fake
    api_app.dependency_overrides[get_agent_embedder] = lambda: FakeEmbedder()
    monkeypatch.setattr("app.api.v1.agents.today", lambda: TODAY)
    return fake


@dataclass
class World:
    ws_a: Workspace
    ws_b: Workspace
    manager_a: User
    prop: Property


@pytest.fixture
def world(
    make_workspace: Callable[[str], Workspace],
    make_user: Callable[[str, Workspace, str], User],
    db_session: Session,
) -> World:
    ws_a = make_workspace("ws-a")
    ws_b = make_workspace("ws-b")
    make_user(ADMIN_A, ws_a, "admin")
    manager_a = make_user(MANAGER_A, ws_a, "property_manager")
    make_user(OTHER_MANAGER_A, ws_a, "property_manager")
    make_user(REVIEWER_A, ws_a, "reviewer")
    make_user(VIEWER_A, ws_a, "viewer")
    make_user(MANAGER_B, ws_b, "property_manager")
    prop = Property(
        workspace_id=ws_a.id, property_code="PROP-001", name="Greenwood Residency",
        property_type="residential", city="Pune", country_code="IN",
    )
    db_session.add(prop)
    db_session.flush()
    db_session.add(
        PropertyLedgerEntry(
            workspace_id=ws_a.id, property_id=prop.id, entry_type="charge", amount=Decimal("42000.00"),
            currency_code="INR", due_date=date(2026, 10, 1), posted_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    db_session.flush()
    return World(ws_a=ws_a, ws_b=ws_b, manager_a=manager_a, prop=prop)


def csrf(test_client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": test_client.cookies.get(settings.csrf_cookie_name) or ""}


def new_session(test_client: TestClient) -> str:
    response = test_client.post(f"{BASE}/sessions", headers=csrf(test_client))
    assert response.status_code == 201
    return response.json()["id"]


def say(test_client: TestClient, session_id: str, content: str) -> Response:
    return test_client.post(
        f"{BASE}/sessions/{session_id}/messages", json={"content": content}, headers=csrf(test_client)
    )


def test_everything_requires_login(client: TestClient) -> None:
    some = uuid.uuid4()
    assert client.post(f"{BASE}/sessions").status_code == 401
    assert client.get(f"{BASE}/sessions").status_code == 401
    assert client.get(f"{BASE}/sessions/{some}").status_code == 401
    assert client.post(f"{BASE}/sessions/{some}/messages", json={"content": "hello"}).status_code == 401


@pytest.mark.parametrize(("email", "allowed"), [(ADMIN_A, True), (MANAGER_A, True), (REVIEWER_A, True), (VIEWER_A, False)])
def test_only_admins_managers_and_reviewers_can_use_the_agent(
    world: World, chat: ScriptedToolChat, login: Callable[[str], TestClient], email: str, allowed: bool
) -> None:
    member = login(email)

    create = member.post(f"{BASE}/sessions", headers=csrf(member))
    listing = member.get(f"{BASE}/sessions")

    assert create.status_code == (201 if allowed else 403)
    assert listing.status_code == (200 if allowed else 403)


def test_creating_a_session_needs_the_csrf_header(
    world: World, chat: ScriptedToolChat, login: Callable[[str], TestClient]
) -> None:
    assert login(MANAGER_A).post(f"{BASE}/sessions").status_code == 403


def test_a_new_session_is_active_and_untitled(
    world: World, chat: ScriptedToolChat, login: Callable[[str], TestClient]
) -> None:
    manager = login(MANAGER_A)

    body = manager.post(f"{BASE}/sessions", headers=csrf(manager)).json()

    assert body["status"] == "active"
    assert body["title"] is None


def test_sessions_are_private_to_their_user(
    world: World, chat: ScriptedToolChat, login: Callable[[str], TestClient]
) -> None:
    mine = new_session(login(MANAGER_A))
    colleague, foreigner = login(OTHER_MANAGER_A), login(MANAGER_B)
    admin = login(ADMIN_A)

    assert [s["id"] for s in login(MANAGER_A).get(f"{BASE}/sessions").json()["items"]] == [mine]
    for stranger in (colleague, foreigner, admin):  # even an admin sees only their own
        assert stranger.get(f"{BASE}/sessions").json()["total"] == 0
        assert stranger.get(f"{BASE}/sessions/{mine}").status_code == 404
        assert say(stranger, mine, "Can I read this?").status_code == 404


def test_listing_is_paged_and_validated(
    world: World, chat: ScriptedToolChat, login: Callable[[str], TestClient]
) -> None:
    manager = login(MANAGER_A)
    for _ in range(3):
        new_session(manager)

    page = manager.get(f"{BASE}/sessions", params={"limit": 2}).json()

    assert (page["total"], len(page["items"])) == (3, 2)
    for params in ({"limit": 0}, {"limit": 101}, {"offset": -1}):
        assert manager.get(f"{BASE}/sessions", params=params).status_code == 422


def test_a_message_is_answered_and_the_tool_trail_is_returned(
    world: World, chat: ScriptedToolChat, login: Callable[[str], TestClient]
) -> None:
    manager = login(MANAGER_A)
    session_id = new_session(manager)
    chat.replies = [
        calls_reply(("get_overdue_status", {"property_code": "PROP-001"})),
        text_reply("INR 42,000.00 is overdue on PROP-001."),
    ]

    response = say(manager, session_id, "How much is overdue on PROP-001?")

    body = response.json()
    assert response.status_code == 200
    assert body["user_message"]["role"] == "user"
    assert body["user_message"]["content"] == "How much is overdue on PROP-001?"
    reply = body["assistant_message"]
    assert reply["content"] == "INR 42,000.00 is overdue on PROP-001."
    assert reply["stop_reason"] == "answered"
    assert reply["model_calls"] == 2
    assert reply["tool_call_count"] == 1
    (call,) = reply["tool_calls"]
    assert (call["tool_name"], call["status"], call["error_code"]) == ("get_overdue_status", "ok", None)
    assert call["arguments"] == {"property_code": "PROP-001"}
    assert call["result_summary"]["any_overdue"] is True


def test_the_whole_conversation_can_be_read_back_in_order(
    world: World, chat: ScriptedToolChat, login: Callable[[str], TestClient]
) -> None:
    manager = login(MANAGER_A)
    session_id = new_session(manager)
    chat.replies = [calls_reply(("get_overdue_status", {"property_code": "PROP-001"})), text_reply("It is overdue.")]
    say(manager, session_id, "Check PROP-001")
    chat.replies = [text_reply("Nothing else.")]
    say(manager, session_id, "Anything else?")

    detail = manager.get(f"{BASE}/sessions/{session_id}").json()

    assert detail["session"]["title"] == "Check PROP-001"
    assert detail["session"]["status"] == "active"
    assert [(m["role"], m["content"]) for m in detail["messages"]] == [
        ("user", "Check PROP-001"),
        ("assistant", "It is overdue."),
        ("user", "Anything else?"),
        ("assistant", "Nothing else."),
    ]
    assert [len(m["tool_calls"]) for m in detail["messages"]] == [0, 1, 0, 0]  # the trail sits on the reply


def test_a_draft_prepared_by_the_agent_waits_in_the_approvals_queue(
    world: World, chat: ScriptedToolChat, login: Callable[[str], TestClient]
) -> None:
    manager = login(MANAGER_A)
    session_id = new_session(manager)
    chat.replies = [
        calls_reply(("prepare_reminder_draft", {"property_code": "PROP-001"})),
        text_reply("A draft is waiting for approval."),
    ]

    say(manager, session_id, "Prepare a reminder for PROP-001")

    queue = login(VIEWER_A).get("/api/v1/approvals").json()
    assert queue["total"] == 1
    item = queue["items"][0]
    assert item["status"] == "pending"
    assert item["payload"]["generated_by"] == "agent"
    assert item["decision_by_name"] is None


def test_a_model_failure_is_a_readable_answer_not_an_error(
    world: World, chat: ScriptedToolChat, login: Callable[[str], TestClient]
) -> None:
    manager = login(MANAGER_A)
    session_id = new_session(manager)
    chat.replies = [OllamaError("OLLAMA_UNAVAILABLE")]

    response = say(manager, session_id, "Hello agent")

    assert response.status_code == 200
    reply = response.json()["assistant_message"]
    assert reply["stop_reason"] == "model_error"
    assert "Ollama" in reply["content"]


def test_a_model_that_never_stops_asking_for_tools_ends_with_the_fixed_message(
    world: World, chat: ScriptedToolChat, login: Callable[[str], TestClient]
) -> None:
    manager = login(MANAGER_A)
    session_id = new_session(manager)
    chat.replies = [calls_reply(("get_overdue_status", {"property_code": "PROP-001"})) for _ in range(5)]

    reply = say(manager, session_id, "Check PROP-001 forever").json()["assistant_message"]

    assert reply["stop_reason"] == "step_limit"
    assert reply["content"] == STOP_TEXT["step_limit"]


@pytest.mark.parametrize(
    "body",
    [{}, {"content": "hi"}, {"content": "x" * 2001}, {"content": "Hello there", "workspace_id": str(uuid.uuid4())},
     {"content": "Hello there", "role": "admin"}],
)
def test_malformed_messages_are_refused_and_nothing_is_stored(
    world: World, chat: ScriptedToolChat, login: Callable[[str], TestClient], db_session: Session, body: dict[str, Any]
) -> None:
    manager = login(MANAGER_A)
    session_id = new_session(manager)

    response = manager.post(f"{BASE}/sessions/{session_id}/messages", json=body, headers=csrf(manager))

    assert response.status_code == 422
    assert db_session.execute(select(func.count()).select_from(AgentMessage)).scalar_one() == 0


def test_a_busy_or_closed_session_cannot_take_another_message(
    world: World, chat: ScriptedToolChat, login: Callable[[str], TestClient], db_session: Session
) -> None:
    manager = login(MANAGER_A)
    session_id = new_session(manager)
    row = db_session.get(AgentSession, uuid.UUID(session_id))
    assert row is not None

    row.status, row.updated_at = "working", datetime.now(UTC)
    db_session.flush()
    busy = say(manager, session_id, "Hello again")
    row.status = "closed"
    db_session.flush()
    closed = say(manager, session_id, "Hello again")

    assert busy.status_code == 409
    assert "still working" in busy.json()["detail"]
    assert closed.status_code == 409


def test_an_unknown_session_is_not_found_and_a_bad_id_is_refused(
    world: World, chat: ScriptedToolChat, login: Callable[[str], TestClient]
) -> None:
    manager = login(MANAGER_A)

    assert manager.get(f"{BASE}/sessions/{uuid.uuid4()}").status_code == 404
    assert say(manager, str(uuid.uuid4()), "Hello there").status_code == 404
    assert manager.get(f"{BASE}/sessions/not-a-uuid").status_code == 422