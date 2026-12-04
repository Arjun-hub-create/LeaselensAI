import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import EMBEDDING_DIMENSIONS
from app.ai.ollama import ChatResult, OllamaError
from app.api.v1.knowledge import get_chat_model, get_embedder
from app.core.config import settings
from app.documents.answering import ANSWER_PROMPT_VERSION
from app.documents.evidence import squash
from app.models import (
    Document,
    DocumentChunk,
    KnowledgeQuery,
    Property,
    User,
    Workspace,
)

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

URL = "/api/v1/knowledge/query"
MODEL = "fake-embed"
ADMIN_A = "a-admin@example.com"
MANAGER_A = "a-manager@example.com"
REVIEWER_A = "a-reviewer@example.com"
VIEWER_A = "a-viewer@example.com"
MANAGER_B = "b-manager@example.com"
PASSAGE = "Policy expiry date: 30 June 2027. Insurer: Harbour Mutual Assurance."


def axis(position: int) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMENSIONS
    vector[position] = 1.0
    return vector


class FakeEmbedder:
    model = MODEL

    def __init__(self, vector: list[float]) -> None:
        self.vector = vector
        self.queries: list[str] = []

    def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return list(self.vector)


class RaisingEmbedder:
    model = MODEL

    def __init__(self, code: str) -> None:
        self.code = code

    def embed_query(self, text: str) -> list[float]:
        raise OllamaError(self.code)


class ScriptedChat:
    def __init__(self) -> None:
        self.replies: list[str] = []
        self.calls: list[list[dict[str, str]]] = []

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        schema: dict[str, Any] | None = None,
        think: bool | None = None,
        num_ctx: int = 4096,
        temperature: float = 0.0,
    ) -> ChatResult:
        self.calls.append(messages)
        return ChatResult(
            content=self.replies.pop(0),
            thinking=None,
            total_seconds=0.0,
            load_seconds=0.0,
            prompt_tokens=100,
            output_tokens=10,
            tokens_per_second=None,
        )


class RaisingChat:
    def __init__(self, code: str) -> None:
        self.code = code
        self.calls = 0

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        schema: dict[str, Any] | None = None,
        think: bool | None = None,
        num_ctx: int = 4096,
        temperature: float = 0.0,
    ) -> ChatResult:
        self.calls += 1
        raise OllamaError(self.code)


@dataclass
class Fakes:
    embedder: Any
    chat: Any


@pytest.fixture
def ai(api_app: FastAPI) -> Fakes:
    """Replace the real embedding and chat models with fakes. Nothing here talks to Ollama."""
    fakes = Fakes(embedder=FakeEmbedder(axis(0)), chat=ScriptedChat())
    api_app.dependency_overrides[get_embedder] = lambda: fakes.embedder
    api_app.dependency_overrides[get_chat_model] = lambda: fakes.chat
    return fakes


@dataclass
class World:
    ws_a: Workspace
    ws_b: Workspace
    user_a: User
    user_b: User


@pytest.fixture
def world(
    make_workspace: Callable[[str], Workspace],
    make_user: Callable[[str, Workspace, str], User],
) -> World:
    ws_a = make_workspace("ws-a")
    ws_b = make_workspace("ws-b")
    make_user(ADMIN_A, ws_a, "admin")
    user_a = make_user(MANAGER_A, ws_a, "property_manager")
    make_user(REVIEWER_A, ws_a, "reviewer")
    make_user(VIEWER_A, ws_a, "viewer")
    user_b = make_user(MANAGER_B, ws_b, "property_manager")
    return World(ws_a=ws_a, ws_b=ws_b, user_a=user_a, user_b=user_b)


def add_document(
    db: Session,
    workspace: Workspace,
    user: User,
    *,
    status: str = "approved",
    name: str = "policy.pdf",
    property_id: uuid.UUID | None = None,
) -> Document:
    token = uuid.uuid4().hex
    document = Document(
        workspace_id=workspace.id,
        property_id=property_id,
        uploaded_by=user.id,
        original_filename=name,
        mime_type="application/pdf",
        file_size_bytes=10,
        sha256=token * 2,
        storage_key=f"key-{token}",
        status=status,
    )
    db.add(document)
    db.flush()
    return document


def add_chunk(
    db: Session,
    document: Document,
    vector: list[float],
    *,
    index: int = 0,
    page: int = 1,
    text: str = PASSAGE,
) -> DocumentChunk:
    chunk = DocumentChunk(
        workspace_id=document.workspace_id,
        document_id=document.id,
        chunk_index=index,
        page_start=page,
        page_end=page,
        chunk_text=text,
        token_count=10,
        embedding=vector,
        embedding_model=MODEL,
    )
    db.add(chunk)
    db.flush()
    return chunk


def add_property(db: Session, workspace: Workspace, code: str) -> Property:
    prop = Property(
        workspace_id=workspace.id,
        property_code=code,
        name=f"Property {code}",
        property_type="residential",
        city="Pune",
        country_code="IN",
    )
    db.add(prop)
    db.flush()
    return prop


def csrf(test_client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": test_client.cookies.get(settings.csrf_cookie_name) or ""}


def ask(test_client: TestClient, question: str, **extra: object) -> Response:
    return test_client.post(URL, json={"question": question, **extra}, headers=csrf(test_client))


def reply(
    answerable: bool, answer: str | None, citations: list[dict[str, Any]] | None = None
) -> str:
    return json.dumps({"answerable": answerable, "answer": answer, "citations": citations or []})


def traces(db: Session, workspace: Workspace) -> list[KnowledgeQuery]:
    return list(
        db.execute(
            select(KnowledgeQuery).where(KnowledgeQuery.workspace_id == workspace.id)
        ).scalars()
    )


@pytest.mark.usefixtures("ai")
def test_asking_requires_login(client: TestClient) -> None:
    assert client.post(URL, json={"question": "When does it expire?"}).status_code == 401


@pytest.mark.usefixtures("world", "ai")
def test_asking_needs_the_csrf_header(login: Callable[[str], TestClient]) -> None:
    viewer = login(VIEWER_A)
    response = viewer.post(URL, json={"question": "When does it expire?"})
    assert response.status_code == 403


@pytest.mark.usefixtures("world", "ai")
@pytest.mark.parametrize("email", [ADMIN_A, MANAGER_A, REVIEWER_A, VIEWER_A])
def test_every_role_may_ask(login: Callable[[str], TestClient], email: str) -> None:
    response = ask(login(email), "When does it expire?")  # nothing is approved, so no sources

    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_evidence"


def test_a_supported_answer_is_returned_with_checked_citations_and_a_saved_trace(
    world: World, login: Callable[[str], TestClient], db_session: Session, ai: Fakes
) -> None:
    document = add_document(db_session, world.ws_a, world.user_a, name="policy.pdf")
    chunk = add_chunk(db_session, document, axis(0), page=2)
    quote = "Policy expiry date: 30 June 2027"
    ai.chat.replies.append(reply(True, "The policy expires on 30 June 2027.", [{"source": 1, "quote": quote}]))
    question = "When does the policy expire?"

    response = ask(login(VIEWER_A), question)  # a viewer may ask

    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "answered"
    assert body["answer"] == "The policy expires on 30 June 2027."
    assert body["message"] is None
    assert body["notes"] == []
    assert body["chat_model"] == settings.ollama_chat_model
    assert body["embed_model"] == MODEL
    assert body["prompt_version"] == ANSWER_PROMPT_VERSION
    assert body["latency_ms"] >= 0
    assert body["citations"] == [
        {
            "chunk_id": str(chunk.id),
            "document_id": str(document.id),
            "document_name": "policy.pdf",
            "page_start": 2,
            "page_end": 2,
            "quote": quote,
        }
    ]
    assert body["sources"][0]["cited"] is True
    assert body["sources"][0]["score"] == pytest.approx(1.0, abs=1e-5)
    assert ai.embedder.queries == [question]

    (row,) = traces(db_session, world.ws_a)
    assert str(row.id) == body["query_id"]
    assert row.status == "answered"
    assert row.answer_text == "The policy expires on 30 June 2027."
    assert row.retrieved_chunk_ids == [str(chunk.id)]
    assert row.cited_chunk_ids == [str(chunk.id)]
    assert row.top_score == pytest.approx(1.0, abs=1e-5)
    assert row.chat_model == settings.ollama_chat_model
    assert row.embed_model == MODEL
    assert row.prompt_version == ANSWER_PROMPT_VERSION
    assert row.top_k == 6
    assert row.latency_ms >= 0
    assert row.error_code is None
    assert row.question_text is None  # the question itself is not kept by default
    assert row.question_hash == hashlib.sha256(squash(question).encode()).hexdigest()


def test_a_model_that_finds_no_answer_gives_insufficient_evidence_and_no_citations(
    world: World, login: Callable[[str], TestClient], db_session: Session, ai: Fakes
) -> None:
    document = add_document(db_session, world.ws_a, world.user_a)
    add_chunk(db_session, document, axis(0))
    ai.chat.replies.append(reply(False, None))

    response = ask(login(VIEWER_A), "What is the monthly parking fee?")

    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "insufficient_evidence"
    assert body["answer"] is None
    assert body["citations"] == []
    assert "could not find enough information" in body["message"]
    (row,) = traces(db_session, world.ws_a)
    assert row.status == "insufficient_evidence"
    assert row.answer_text is None
    assert row.cited_chunk_ids == []
    assert len(row.retrieved_chunk_ids) == 1


def test_an_invented_quote_never_reaches_the_reader(
    world: World, login: Callable[[str], TestClient], db_session: Session, ai: Fakes
) -> None:
    document = add_document(db_session, world.ws_a, world.user_a)
    add_chunk(db_session, document, axis(0))
    invented = {"source": 1, "quote": "The policy expires on 31 December 2099"}
    ai.chat.replies.append(reply(True, "It expires in 2099.", [invented]))

    body = ask(login(VIEWER_A), "When does the policy expire?").json()

    assert body["status"] == "insufficient_evidence"
    assert body["answer"] is None
    assert body["citations"] == []
    assert "ANSWER_UNSUPPORTED" in body["notes"]
    (row,) = traces(db_session, world.ws_a)
    assert row.answer_text is None
    assert row.cited_chunk_ids == []


def test_documents_that_are_not_approved_are_never_searched_and_the_model_is_not_asked(
    world: World, login: Callable[[str], TestClient], db_session: Session, ai: Fakes
) -> None:
    for status in ("needs_review", "processing", "rejected"):
        hidden = add_document(db_session, world.ws_a, world.user_a, status=status)
        add_chunk(db_session, hidden, axis(0), text=f"hidden {status} passage")

    body = ask(login(VIEWER_A), "When does the policy expire?").json()

    assert body["status"] == "insufficient_evidence"
    assert body["notes"] == ["NO_SOURCES"]
    assert body["sources"] == []
    assert ai.chat.calls == []
    (row,) = traces(db_session, world.ws_a)
    assert row.retrieved_chunk_ids == []
    assert row.top_score is None


def test_another_workspaces_documents_are_never_shown_to_the_model(
    world: World, login: Callable[[str], TestClient], db_session: Session, ai: Fakes
) -> None:
    mine = add_document(db_session, world.ws_a, world.user_a)
    add_chunk(db_session, mine, axis(0), text="my passage about the policy")
    theirs = add_document(db_session, world.ws_b, world.user_b)
    add_chunk(db_session, theirs, axis(0), text="their secret passage")  # an identical vector
    ai.chat.replies.append(reply(False, None))

    body = ask(login(VIEWER_A), "When does the policy expire?").json()

    assert [s["document_id"] for s in body["sources"]] == [str(mine.id)]
    prompt = ai.chat.calls[0][1]["content"]
    assert "my passage" in prompt
    assert "secret" not in prompt


def test_results_can_be_limited_to_one_property(
    world: World, login: Callable[[str], TestClient], db_session: Session, ai: Fakes
) -> None:
    first = add_property(db_session, world.ws_a, "P-1")
    second = add_property(db_session, world.ws_a, "P-2")
    doc_first = add_document(db_session, world.ws_a, world.user_a, property_id=first.id)
    doc_second = add_document(db_session, world.ws_a, world.user_a, property_id=second.id)
    add_chunk(db_session, doc_first, axis(0), text="first property passage")
    add_chunk(db_session, doc_second, axis(0), text="second property passage")
    ai.chat.replies.append(reply(False, None))

    body = ask(login(VIEWER_A), "anything at all?", property_id=str(first.id)).json()

    assert [s["document_id"] for s in body["sources"]] == [str(doc_first.id)]
    (row,) = traces(db_session, world.ws_a)
    assert row.property_id == first.id


def test_a_property_from_another_workspace_is_not_found_and_nothing_is_saved(
    world: World, login: Callable[[str], TestClient], db_session: Session, ai: Fakes
) -> None:
    foreign = add_property(db_session, world.ws_b, "P-9")

    response = ask(login(VIEWER_A), "anything at all?", property_id=str(foreign.id))

    assert response.status_code == 404
    assert ai.chat.calls == []
    assert traces(db_session, world.ws_a) == []


def test_top_k_limits_how_many_passages_are_retrieved(
    world: World, login: Callable[[str], TestClient], db_session: Session, ai: Fakes
) -> None:
    document = add_document(db_session, world.ws_a, world.user_a)
    add_chunk(db_session, document, axis(0), index=0, text="closest passage")
    add_chunk(db_session, document, axis(1), index=1, text="further passage")
    ai.chat.replies.append(reply(False, None))

    body = ask(login(VIEWER_A), "anything at all?", top_k=1).json()

    assert len(body["sources"]) == 1
    (row,) = traces(db_session, world.ws_a)
    assert row.top_k == 1
    assert len(row.retrieved_chunk_ids) == 1


def test_the_question_text_is_kept_only_when_switched_on(
    world: World,
    login: Callable[[str], TestClient],
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "store_question_text", True)

    ask(login(VIEWER_A), "When does the policy expire?")

    (row,) = traces(db_session, world.ws_a)
    assert row.question_text == "When does the policy expire?"


def test_an_unreachable_model_gives_a_plain_503_and_a_failed_trace(
    world: World, login: Callable[[str], TestClient], db_session: Session, ai: Fakes
) -> None:
    ai.embedder = RaisingEmbedder("OLLAMA_UNAVAILABLE")

    response = ask(login(VIEWER_A), "When does the policy expire?")

    assert response.status_code == 503
    assert "Ollama" in response.json()["detail"]
    (row,) = traces(db_session, world.ws_a)
    assert row.status == "failed"
    assert row.error_code == "OLLAMA_UNAVAILABLE"
    assert row.answer_text is None
    assert row.retrieved_chunk_ids == []


def test_a_slow_chat_model_gives_a_timeout_message_and_a_failed_trace(
    world: World, login: Callable[[str], TestClient], db_session: Session, ai: Fakes
) -> None:
    document = add_document(db_session, world.ws_a, world.user_a)
    add_chunk(db_session, document, axis(0))
    ai.chat = RaisingChat("OLLAMA_TIMEOUT")

    response = ask(login(VIEWER_A), "When does the policy expire?")

    assert response.status_code == 503
    assert "too long" in response.json()["detail"]
    (row,) = traces(db_session, world.ws_a)
    assert row.status == "failed"
    assert row.error_code == "OLLAMA_TIMEOUT"


def test_two_unusable_replies_give_a_503_and_a_failed_trace_that_keeps_what_was_retrieved(
    world: World, login: Callable[[str], TestClient], db_session: Session, ai: Fakes
) -> None:
    document = add_document(db_session, world.ws_a, world.user_a)
    chunk = add_chunk(db_session, document, axis(0))
    ai.chat.replies.extend(["garbage", "{}"])

    response = ask(login(VIEWER_A), "When does the policy expire?")

    assert response.status_code == 503
    assert "usable answer" in response.json()["detail"]
    (row,) = traces(db_session, world.ws_a)
    assert row.status == "failed"
    assert row.error_code == "MODEL_OUTPUT_INVALID"
    assert row.retrieved_chunk_ids == [str(chunk.id)]
    assert row.answer_text is None


@pytest.mark.usefixtures("world", "ai")
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"question": "hi"},
        {"question": "x" * 501},
        {"question": "A valid question", "workspace_id": str(uuid.uuid4())},
        {"question": "A valid question", "top_k": 0},
        {"question": "A valid question", "top_k": 11},
        {"question": "A valid question", "property_id": "not-a-uuid"},
        {"question": "A valid question", "document_ids": [str(uuid.uuid4()) for _ in range(21)]},
    ],
)
def test_malformed_questions_are_refused(
    login: Callable[[str], TestClient], body: dict[str, Any]
) -> None:
    viewer = login(VIEWER_A)
    response = viewer.post(URL, json=body, headers=csrf(viewer))
    assert response.status_code == 422