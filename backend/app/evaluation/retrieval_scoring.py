"""Score document search and answers against the written-down expectations.

Pure code: no model and no database, so the scoring itself can be tested.
Counts are reported as "x of n", never as a bare percentage, because the sample is tiny.
MRR (mean reciprocal rank) is the one decimal: 1.0 means the right passage was always first.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median
from typing import Literal

from app.documents.evidence import squash

Verdict = Literal[
    "correct",
    "wrong",
    "abstained",
    "failed",
    "correct_abstention",
    "answered_anyway",
]
GOOD_VERDICTS: tuple[Verdict, ...] = ("correct", "correct_abstention")
RECALL_KS = (1, 3, 6)
TOP_HITS_KEPT = 3


@dataclass(frozen=True)
class RankedHit:
    document_key: str
    page: int
    score: float  # cosine similarity: 1.0 is the same direction. Not a probability.


@dataclass(frozen=True)
class CitedPlace:
    document_key: str
    page: int
    quote: str


@dataclass(frozen=True)
class QuestionResult:
    case_id: str
    tags: tuple[str, ...]
    answerable: bool
    retrieved: bool  # False if the question could not even be embedded and searched
    error_code: str | None  # a stable code, never text
    rank: int | None  # 1-based position of the expected passage, or None if it was not retrieved
    top_score: float | None
    top_hits: tuple[RankedHit, ...]
    verdict: Verdict | None  # None in a retrieval-only run
    key_present: bool | None
    cited_expected: bool | None
    status: str | None
    answer: str | None
    citations: tuple[CitedPlace, ...]
    notes: tuple[str, ...]
    seconds: float


def rank_of(
    expected_document: str, expected_page: int, hits: Sequence[RankedHit]
) -> int | None:
    """Position (1 is best) of the first retrieved passage that is the expected page, or None."""
    for position, hit in enumerate(hits, start=1):
        if hit.document_key == expected_document and hit.page == expected_page:
            return position
    return None


def contains_answer_key(answer: str | None, keys: Sequence[str]) -> bool:
    """True if the answer contains any expected string, ignoring capitals and spacing."""
    if not answer:
        return False
    folded = squash(answer)
    return any(squash(key) in folded for key in keys if key.strip())


def judge_answer(
    *,
    answerable: bool,
    status: str,
    answer: str | None,
    citations: Sequence[CitedPlace],
    expected_document: str | None,
    expected_page: int | None,
    answer_keys: Sequence[str],
) -> tuple[Verdict, bool | None, bool | None]:
    """The verdict, whether an expected string was in the answer, and whether the expected page was cited."""
    if status == "failed":
        return "failed", None, None
    if not answerable:
        if status == "insufficient_evidence":
            return "correct_abstention", None, None
        return "answered_anyway", None, None
    if status != "answered":
        return "abstained", None, None
    key_present = contains_answer_key(answer, answer_keys)
    cited_expected = any(
        place.document_key == expected_document and place.page == expected_page
        for place in citations
    )
    verdict: Verdict = "correct" if key_present and cited_expected else "wrong"
    return verdict, key_present, cited_expected


def needs_attention(result: QuestionResult) -> bool:
    if result.error_code is not None:
        return True
    if result.answerable and result.rank is None:
        return True
    return result.verdict is not None and result.verdict not in GOOD_VERDICTS


@dataclass(frozen=True)
class RetrievalSummary:
    questions: int
    answerable: int
    unanswerable: int
    failed: int
    retrieved_answerable: int  # the denominator for recall and MRR
    recall_at: dict[int, int]  # k -> how many answerable questions had the right passage in the top k
    mrr: float | None
    answerable_top_min: float | None
    answerable_top_max: float | None
    unanswerable_top_min: float | None
    unanswerable_top_max: float | None
    answers_run: bool
    correct: int
    wrong: int
    abstained: int
    correct_abstentions: int
    answered_anyway: int
    median_seconds: float | None
    max_seconds: float | None

    @property
    def confident_errors(self) -> int:
        """A wrong answer, or an answer given although the documents do not contain it."""
        return self.wrong + self.answered_anyway

    @property
    def scores_separable(self) -> bool | None:
        """True if every answerable question's best score beat every unanswerable one's, on this sample."""
        if self.answerable_top_min is None or self.unanswerable_top_max is None:
            return None
        return self.answerable_top_min > self.unanswerable_top_max


def _extremes(values: Sequence[float]) -> tuple[float | None, float | None]:
    return (min(values), max(values)) if values else (None, None)


def summarise_retrieval(results: Sequence[QuestionResult], top_k: int) -> RetrievalSummary:
    answerable = [r for r in results if r.answerable]
    retrieved = [r for r in answerable if r.retrieved]
    recall_at = {
        k: sum(1 for r in retrieved if r.rank is not None and r.rank <= k)
        for k in RECALL_KS
        if k <= top_k
    }
    mrr = (
        sum((1 / r.rank) if r.rank is not None else 0.0 for r in retrieved) / len(retrieved)
        if retrieved
        else None
    )
    answerable_tops = [r.top_score for r in retrieved if r.top_score is not None]
    unanswerable_tops = [
        r.top_score
        for r in results
        if not r.answerable and r.retrieved and r.top_score is not None
    ]
    answerable_min, answerable_max = _extremes(answerable_tops)
    unanswerable_min, unanswerable_max = _extremes(unanswerable_tops)
    verdicts = [r.verdict for r in results if r.verdict is not None]
    timed = [r.seconds for r in results if r.error_code is None]
    return RetrievalSummary(
        questions=len(results),
        answerable=len(answerable),
        unanswerable=len(results) - len(answerable),
        failed=sum(1 for r in results if r.error_code is not None),
        retrieved_answerable=len(retrieved),
        recall_at=recall_at,
        mrr=mrr,
        answerable_top_min=answerable_min,
        answerable_top_max=answerable_max,
        unanswerable_top_min=unanswerable_min,
        unanswerable_top_max=unanswerable_max,
        answers_run=bool(verdicts),
        correct=verdicts.count("correct"),
        wrong=verdicts.count("wrong"),
        abstained=verdicts.count("abstained"),
        correct_abstentions=verdicts.count("correct_abstention"),
        answered_anyway=verdicts.count("answered_anyway"),
        median_seconds=median(timed) if timed else None,
        max_seconds=max(timed) if timed else None,
    )