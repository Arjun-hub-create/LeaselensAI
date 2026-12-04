import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import EMBEDDING_DIMENSIONS, EmbedResult
from app.ai.ollama import ChatResult, OllamaError
from app.core.config import settings
from app.evaluation.retrieval_fixtures import CorpusDocument, QuestionCase
from app.evaluation.retrieval_runner import (
    build_sandbox,
    run_retrieval_evaluation,
    write_report,
)
from app.evaluation.retrieval_scoring import needs_attention
from app.models import Document, DocumentChunk, Workspace

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

FOOTER = "Fictional test document."
KEYWORDS = (("alpha", 0), ("bravo", 1), ("charlie", 2))
OTHER_AXIS = 9

CORPUS = (
    CorpusDocument(
        key="doc_a",
        filename="a.pdf",
        document_type="insurance_policy",
        pages=(
            f"Alpha insurance certificate. Policy number: POL-A-1. {FOOTER}",
            f"Charlie schedule of cover. Policy expiry date: 30 June 2027. {FOOTER}",
        ),
    ),
    CorpusDocument(
        key="doc_b",
        filename="b.pdf",
        document_type="lease",
        pages=(f"Bravo lease agreement. Monthly rent: INR 5,000 per month. {FOOTER}",),
    ),
)

EXPIRY = QuestionCase(
    case_id="expiry", question="Charlie expiry?", tags=("date",),
    expected_document="doc_a", expected_page=2, answer_keys=("30 June 2027",),
)
RENT = QuestionCase(
    case_id="rent", question="Bravo rent?", tags=("number",),
    expected_document="doc_b", expected_page=1, answer_keys=("5,000",),
)
NONE = QuestionCase(
    case_id="none", question="Zulu parking fee?", tags=("unanswerable",),
    expected_document=None, expected_page=None,
)
MISS = QuestionCase(
    case_id="miss", question="Alpha policy?", tags=(),
    expected_document="doc_b", expected_page=1, answer_keys=("5,000",),
)


def axis(position: int) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMENSIONS
    vector[position] = 1.0
    return vector


def axis_for(text: str) -> list[float]:
    lowered = text.lower()
    return axis(next((position for word, position in KEYWORDS if word in lowered), OTHER_AXIS))


class FakeEmbedder:
    """Gives a text the vector of the first keyword it contains. It never talks to a model."""

    model = "fake-embed"

    def __init__(self) -> None:
        self.document_calls = 0

    def embed_documents(self, texts: Sequence[str]) -> EmbedResult:
        self.document_calls += 1
        return EmbedResult(
            vectors=[axis_for(text) for text in texts],
            prompt_tokens=None,
            total_seconds=0.0,
            load_seconds=0.0,
        )

    def embed_query(self, text: str) -> list[float]:
        return axis_for(text)


class FailingQueryEmbedder(FakeEmbedder):
    """Indexing works, but every question fails to embed."""

    def __init__(self, code: str) -> None:
        super().__init__()
        self.code = code

    def embed_query(self, text: str) -> list[float]:
        raise OllamaError(self.code)


class ScriptedChat:
    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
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

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        schema: dict[str, Any] | None = None,
        think: bool | None = None,
        num_ctx: int = 4096,
        temperature: float = 0.0,
    ) -> ChatResult:
        raise OllamaError(self.code)


def reply(
    answerable: bool, answer: str | None, citations: list[dict[str, Any]] | None = None
) -> str:
    return json.dumps({"answerable": answerable, "answer": answer, "citations": citations or []})


def cite(source: int, quote: str) -> dict[str, Any]:
    return {"source": source, "quote": quote}


EXPIRY_QUOTE = "Policy expiry date: 30 June 2027"
RENT_QUOTE = "Monthly rent: INR 5,000 per month"


def run(
    db: Session,
    chat: Any,
    cases: Sequence[QuestionCase],
    *,
    embedder: FakeEmbedder | None = None,
    top_k: int = 6,
):
    return run_retrieval_evaluation(
        db, embedder or FakeEmbedder(), chat, CORPUS, cases, top_k=top_k
    )


def test_the_sandbox_holds_the_collection_as_approved_indexed_documents(
    db_session: Session,
) -> None:
    embedder = FakeEmbedder()

    sandbox = build_sandbox(db_session, embedder, CORPUS)

    workspace = db_session.get(Workspace, sandbox.workspace_id)
    assert workspace is not None
    assert workspace.slug.startswith("eval-sandbox-")
    assert workspace.is_demo is True
    documents = list(
        db_session.execute(
            select(Document).where(Document.workspace_id == sandbox.workspace_id)
        ).scalars()
    )
    assert sorted(document.original_filename for document in documents) == ["a.pdf", "b.pdf"]
    assert {document.status for document in documents} == {"approved"}
    assert sorted(sandbox.key_by_document_id.values()) == ["doc_a", "doc_b"]
    chunks = list(
        db_session.execute(
            select(DocumentChunk).where(DocumentChunk.workspace_id == sandbox.workspace_id)
        ).scalars()
    )
    assert len(chunks) == 3
    assert {chunk.embedding_model for chunk in chunks} == {"fake-embed"}
    assert embedder.document_calls == 2  # one call per document


def test_building_the_sandbox_twice_does_not_clash(db_session: Session) -> None:
    first = build_sandbox(db_session, FakeEmbedder(), CORPUS)
    second = build_sandbox(db_session, FakeEmbedder(), CORPUS)

    assert first.workspace_id != second.workspace_id


def test_a_search_only_run_ranks_the_expected_passages(db_session: Session) -> None:
    results = run(db_session, None, [EXPIRY, RENT, NONE])

    by_id = {result.case_id: result for result in results}
    assert [result.case_id for result in results] == ["expiry", "rent", "none"]
    assert all(result.retrieved for result in results)
    assert all(result.verdict is None for result in results)  # no answers were asked for
    assert by_id["expiry"].rank == 1
    assert by_id["rent"].rank == 1
    assert by_id["expiry"].top_score == pytest.approx(1.0, abs=1e-5)
    assert by_id["expiry"].top_hits[0].document_key == "doc_a"
    assert by_id["expiry"].top_hits[0].page == 2
    assert len(by_id["expiry"].top_hits) == 3
    assert by_id["none"].answerable is False
    assert by_id["none"].rank is None
    assert by_id["none"].top_score == pytest.approx(0.0, abs=1e-5)


def test_a_passage_outside_the_retrieved_few_has_no_rank(db_session: Session) -> None:
    (result,) = run(db_session, None, [MISS], top_k=1)

    assert result.rank is None
    assert len(result.top_hits) == 1
    assert result.top_hits[0].document_key == "doc_a"
    assert needs_attention(result) is True


def test_answers_are_judged_against_the_written_expectations(db_session: Session) -> None:
    chat = ScriptedChat(
        [
            reply(True, "It expires on 30 June 2027.", [cite(1, EXPIRY_QUOTE)]),
            reply(True, "The rent is INR 5,000 per month.", [cite(1, RENT_QUOTE)]),
            reply(False, None),
        ]
    )

    results = run(db_session, chat, [EXPIRY, RENT, NONE])

    assert [result.verdict for result in results] == ["correct", "correct", "correct_abstention"]
    assert chat.calls == 3
    expiry = results[0]
    assert expiry.status == "answered"
    assert expiry.key_present is True
    assert expiry.cited_expected is True
    assert expiry.citations[0].document_key == "doc_a"
    assert expiry.citations[0].page == 2
    assert not any(needs_attention(result) for result in results)


def test_the_right_citation_with_the_wrong_words_is_wrong(db_session: Session) -> None:
    chat = ScriptedChat([reply(True, "It expires in 2030.", [cite(1, EXPIRY_QUOTE)])])

    (result,) = run(db_session, chat, [EXPIRY])

    assert result.verdict == "wrong"
    assert result.key_present is False
    assert result.cited_expected is True


def test_the_right_words_citing_some_other_passage_are_wrong(db_session: Session) -> None:
    # Source 2 is one of the passages that do not match. The footer sentence is in every passage.
    chat = ScriptedChat(
        [reply(True, "The rent is INR 5,000 per month.", [cite(2, "Fictional test document.")])]
    )

    (result,) = run(db_session, chat, [RENT])

    assert result.verdict == "wrong"
    assert result.key_present is True
    assert result.cited_expected is False


def test_answering_a_question_the_documents_cannot_answer_is_caught(db_session: Session) -> None:
    chat = ScriptedChat(
        [reply(True, "Parking costs INR 500.", [cite(1, "Fictional test document.")])]
    )

    (result,) = run(db_session, chat, [NONE])

    assert result.verdict == "answered_anyway"
    assert needs_attention(result) is True


def test_refusing_an_answerable_question_is_abstained(db_session: Session) -> None:
    (result,) = run(db_session, ScriptedChat([reply(False, None)]), [EXPIRY])

    assert result.verdict == "abstained"
    assert result.rank == 1


def test_an_answer_with_an_invented_quote_is_discarded_and_counts_as_abstained(
    db_session: Session,
) -> None:
    chat = ScriptedChat([reply(True, "It expires soon.", [cite(1, "made up words that are not there")])])

    (result,) = run(db_session, chat, [EXPIRY])

    assert result.verdict == "abstained"
    assert result.status == "insufficient_evidence"
    assert "ANSWER_UNSUPPORTED" in result.notes


def test_two_unusable_replies_are_a_failed_question_that_keeps_its_search_result(
    db_session: Session,
) -> None:
    chat = ScriptedChat(["garbage", "{}"])

    (result,) = run(db_session, chat, [EXPIRY])

    assert chat.calls == 2
    assert result.verdict == "failed"
    assert result.error_code == "MODEL_OUTPUT_INVALID"
    assert result.rank == 1
    assert needs_attention(result) is True


def test_a_chat_model_that_times_out_fails_the_question_but_keeps_the_search_result(
    db_session: Session,
) -> None:
    (result,) = run(db_session, RaisingChat("OLLAMA_TIMEOUT"), [EXPIRY])

    assert result.verdict == "failed"
    assert result.error_code == "OLLAMA_TIMEOUT"
    assert result.retrieved is True
    assert result.rank == 1


def test_a_question_that_cannot_be_embedded_is_recorded_and_the_run_carries_on(
    db_session: Session,
) -> None:
    results = run(db_session, None, [EXPIRY, RENT], embedder=FailingQueryEmbedder("OLLAMA_TIMEOUT"))

    assert len(results) == 2
    assert all(result.error_code == "OLLAMA_TIMEOUT" for result in results)
    assert all(result.retrieved is False for result in results)
    assert all(result.rank is None for result in results)


def test_the_run_stops_early_when_ollama_cannot_be_reached(db_session: Session) -> None:
    results = run(
        db_session, None, [EXPIRY, RENT, NONE], embedder=FailingQueryEmbedder("OLLAMA_UNAVAILABLE")
    )

    assert len(results) == 1
    assert results[0].error_code == "OLLAMA_UNAVAILABLE"


def test_progress_is_reported_for_every_question(db_session: Session) -> None:
    seen: list[tuple[int, int, str]] = []

    run_retrieval_evaluation(
        db_session,
        FakeEmbedder(),
        None,
        CORPUS,
        [EXPIRY, NONE],
        top_k=6,
        progress=lambda index, total, result: seen.append((index, total, result.case_id)),
    )

    assert seen == [(1, 2, "expiry"), (2, 2, "none")]


def test_the_report_is_valid_json_with_what_is_needed_to_compare_runs(
    db_session: Session, tmp_path: Path
) -> None:
    results = run(db_session, None, [EXPIRY, NONE])
    started = datetime(2026, 11, 26, 9, 30, tzinfo=UTC)

    path = write_report(
        tmp_path / "reports",
        results,
        top_k=6,
        retrieval_only=True,
        embedding_model="fake-embed",
        chat_model="fake-chat",
        started_at=started,
        finished_at=started,
    )

    assert path.name == "retrieval-20261126-093000.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["kind"] == "retrieval"
    assert report["dataset_version"] == "r1"
    assert report["retrieval_only"] is True
    assert report["chat_model"] is None  # no answers were asked for, so no chat model is claimed
    assert report["answer_prompt_version"] is None
    assert report["embedding_model"] == "fake-embed"
    assert report["top_k"] == 6
    assert report["think"] is False
    assert report["summary"]["questions"] == 2
    assert report["summary"]["answerable"] == 1
    assert report["summary"]["confident_errors"] == 0
    assert report["summary"]["scores_separable"] is True  # 1.0 against 0.0
    assert report["questions"][0]["case_id"] == "expiry"
    assert "anecdotal" in report["note"]


def test_a_report_of_a_run_with_answers_names_the_chat_model_and_prompt(
    db_session: Session, tmp_path: Path
) -> None:
    chat = ScriptedChat([reply(False, None)])
    results = run(db_session, chat, [EXPIRY])
    started = datetime(2026, 11, 26, 9, 30, tzinfo=UTC)

    path = write_report(
        tmp_path,
        results,
        top_k=6,
        retrieval_only=False,
        embedding_model="fake-embed",
        chat_model="fake-chat",
        started_at=started,
        finished_at=started,
    )

    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["retrieval_only"] is False
    assert report["chat_model"] == "fake-chat"
    assert report["answer_prompt_version"] == "answer-v1"
    assert report["summary"]["abstained"] == 1