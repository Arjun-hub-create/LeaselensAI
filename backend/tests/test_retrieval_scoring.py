from dataclasses import replace
from typing import Any

import pytest

from app.evaluation.retrieval_scoring import (
    CitedPlace,
    QuestionResult,
    RankedHit,
    contains_answer_key,
    judge_answer,
    needs_attention,
    rank_of,
    summarise_retrieval,
)


def hit(key: str, page: int, score: float = 0.5) -> RankedHit:
    return RankedHit(document_key=key, page=page, score=score)


def place(key: str, page: int, quote: str = "a quote") -> CitedPlace:
    return CitedPlace(document_key=key, page=page, quote=quote)


def make_result(**overrides: Any) -> QuestionResult:
    values: dict[str, Any] = {
        "case_id": "q",
        "tags": (),
        "answerable": True,
        "retrieved": True,
        "error_code": None,
        "rank": 1,
        "top_score": 0.8,
        "top_hits": (),
        "verdict": "correct",
        "key_present": True,
        "cited_expected": True,
        "status": "answered",
        "answer": "an answer",
        "citations": (),
        "notes": (),
        "seconds": 1.0,
    }
    values.update(overrides)
    return QuestionResult(**values)


# ---- rank_of ----


def test_the_rank_is_the_position_of_the_expected_page() -> None:
    hits = [hit("a", 1), hit("b", 2), hit("a", 2)]

    assert rank_of("a", 1, hits) == 1
    assert rank_of("b", 2, hits) == 2
    assert rank_of("a", 2, hits) == 3


def test_a_passage_that_was_not_retrieved_has_no_rank() -> None:
    assert rank_of("c", 1, [hit("a", 1)]) is None
    assert rank_of("a", 9, [hit("a", 1)]) is None
    assert rank_of("a", 1, []) is None


# ---- contains_answer_key ----


def test_an_answer_is_matched_ignoring_capitals_and_spacing() -> None:
    assert contains_answer_key("The policy expires on 31 August 2027.", ["31 August 2027"])
    assert contains_answer_key("It ends on 31   AUGUST\n2027", ["31 august 2027"])


def test_any_one_expected_string_is_enough() -> None:
    assert contains_answer_key("Sixty days notice.", ["60 days", "sixty"])
    assert not contains_answer_key("Ninety days notice.", ["60 days", "sixty"])


def test_no_answer_or_blank_keys_never_match() -> None:
    assert not contains_answer_key(None, ["x"])
    assert not contains_answer_key("", ["x"])
    assert not contains_answer_key("something", ["   "])
    assert not contains_answer_key("something", [])


# ---- judge_answer ----


def judge(**overrides: Any) -> tuple[str, bool | None, bool | None]:
    values: dict[str, Any] = {
        "answerable": True,
        "status": "answered",
        "answer": "It expires on 31 August 2027.",
        "citations": [place("ins_greenwood", 2)],
        "expected_document": "ins_greenwood",
        "expected_page": 2,
        "answer_keys": ["31 August 2027"],
    }
    values.update(overrides)
    return judge_answer(**values)


def test_the_right_words_with_the_right_page_cited_is_correct() -> None:
    assert judge() == ("correct", True, True)


def test_the_right_words_citing_the_wrong_page_is_wrong() -> None:
    assert judge(citations=[place("ins_greenwood", 1)]) == ("wrong", True, False)


def test_citing_the_near_duplicate_document_is_wrong() -> None:
    assert judge(citations=[place("ins_cedar", 2)]) == ("wrong", True, False)


def test_citing_the_right_page_with_the_wrong_words_is_wrong() -> None:
    assert judge(answer="It expires in 2030.") == ("wrong", False, True)


def test_any_one_citation_on_the_expected_page_counts() -> None:
    citations = [place("ins_cedar", 2), place("ins_greenwood", 2)]
    assert judge(citations=citations) == ("correct", True, True)


def test_refusing_an_answerable_question_is_abstained() -> None:
    assert judge(status="insufficient_evidence", answer=None, citations=[]) == (
        "abstained",
        None,
        None,
    )


def test_saying_not_enough_evidence_to_an_unanswerable_question_is_correct() -> None:
    result = judge(
        answerable=False,
        status="insufficient_evidence",
        answer=None,
        citations=[],
        expected_document=None,
        expected_page=None,
        answer_keys=[],
    )
    assert result == ("correct_abstention", None, None)


def test_answering_an_unanswerable_question_is_answered_anyway() -> None:
    result = judge(
        answerable=False,
        status="answered",
        expected_document=None,
        expected_page=None,
        answer_keys=[],
    )
    assert result == ("answered_anyway", None, None)


@pytest.mark.parametrize("answerable", [True, False])
def test_a_failed_attempt_is_failed_either_way(answerable: bool) -> None:
    assert judge(answerable=answerable, status="failed", answer=None, citations=[]) == (
        "failed",
        None,
        None,
    )


# ---- needs_attention ----


def test_a_good_result_needs_no_attention() -> None:
    assert needs_attention(make_result()) is False
    assert needs_attention(make_result(answerable=False, rank=None, verdict="correct_abstention")) is False


def test_an_error_always_needs_attention() -> None:
    assert needs_attention(make_result(error_code="OLLAMA_TIMEOUT")) is True


def test_an_answerable_question_whose_passage_was_not_found_needs_attention_even_without_answers() -> None:
    assert needs_attention(make_result(rank=None, verdict=None)) is True


def test_a_search_only_result_that_found_its_passage_needs_no_attention() -> None:
    assert needs_attention(make_result(verdict=None)) is False
    assert needs_attention(make_result(answerable=False, rank=None, verdict=None)) is False


@pytest.mark.parametrize("verdict", ["wrong", "abstained", "answered_anyway", "failed"])
def test_every_bad_verdict_needs_attention(verdict: str) -> None:
    assert needs_attention(make_result(verdict=verdict)) is True


# ---- summarise_retrieval ----


def mixed_results() -> list[QuestionResult]:
    return [
        make_result(case_id="r1", rank=1, top_score=0.8, verdict="correct", seconds=10.0),
        make_result(case_id="r2", rank=3, top_score=0.6, verdict="wrong", seconds=20.0),
        make_result(case_id="r3", rank=None, top_score=0.5, verdict="abstained", seconds=30.0),
        make_result(
            case_id="r4", answerable=False, rank=None, top_score=0.55,
            verdict="correct_abstention", seconds=40.0,
        ),
        make_result(
            case_id="r5", answerable=False, rank=None, top_score=0.45,
            verdict="answered_anyway", seconds=50.0,
        ),
        make_result(
            case_id="r6", retrieved=False, error_code="OLLAMA_TIMEOUT", rank=None,
            top_score=None, verdict=None, seconds=300.0,
        ),
    ]


def test_the_summary_counts_search_results() -> None:
    summary = summarise_retrieval(mixed_results(), top_k=6)

    assert summary.questions == 6
    assert summary.answerable == 4
    assert summary.unanswerable == 2
    assert summary.failed == 1
    assert summary.retrieved_answerable == 3  # the question that could not be searched is left out
    assert summary.recall_at == {1: 1, 3: 2, 6: 2}
    assert summary.mrr == pytest.approx((1 + 1 / 3 + 0) / 3)


def test_the_summary_counts_answers() -> None:
    summary = summarise_retrieval(mixed_results(), top_k=6)

    assert summary.answers_run is True
    assert summary.correct == 1
    assert summary.wrong == 1
    assert summary.abstained == 1
    assert summary.correct_abstentions == 1
    assert summary.answered_anyway == 1
    assert summary.confident_errors == 2


def test_the_summary_reports_the_score_ranges_and_whether_they_overlap() -> None:
    summary = summarise_retrieval(mixed_results(), top_k=6)

    assert (summary.answerable_top_min, summary.answerable_top_max) == (0.5, 0.8)
    assert (summary.unanswerable_top_min, summary.unanswerable_top_max) == (0.45, 0.55)
    assert summary.scores_separable is False  # 0.5 is not above 0.55

    clean = [
        make_result(case_id="a", top_score=0.7),
        make_result(case_id="b", answerable=False, rank=None, top_score=0.5, verdict="correct_abstention"),
    ]
    assert summarise_retrieval(clean, top_k=6).scores_separable is True


def test_timings_leave_out_questions_that_failed() -> None:
    summary = summarise_retrieval(mixed_results(), top_k=6)

    assert summary.median_seconds == 30.0
    assert summary.max_seconds == 50.0


def test_recall_is_only_reported_for_cut_offs_that_were_actually_used() -> None:
    assert summarise_retrieval(mixed_results(), top_k=3).recall_at == {1: 1, 3: 2}
    assert summarise_retrieval(mixed_results(), top_k=1).recall_at == {1: 1}


def test_a_search_only_run_has_no_answer_counts() -> None:
    results = [replace(result, verdict=None) for result in mixed_results()]

    summary = summarise_retrieval(results, top_k=6)

    assert summary.answers_run is False
    assert summary.correct == 0
    assert summary.confident_errors == 0
    assert summary.mrr is not None


def test_an_empty_run_has_nothing_to_report() -> None:
    summary = summarise_retrieval([], top_k=6)

    assert summary.questions == 0
    assert summary.mrr is None
    assert summary.median_seconds is None
    assert summary.scores_separable is None
    assert summary.recall_at == {1: 0, 3: 0, 6: 0}