import pytest

from app.documents.chunking import chunk_pages
from app.documents.evidence import squash
from app.documents.prompts import DOCUMENT_TYPES
from app.evaluation.retrieval_fixtures import CASES, CORPUS, QuestionCase

DOCUMENTS = {document.key: document for document in CORPUS}
CASE_IDS = [case.case_id for case in CASES]
ANSWERABLE = [case for case in CASES if case.answerable]
UNANSWERABLE = [case for case in CASES if not case.answerable]


def document_text(key: str) -> str:
    return squash(" ".join(DOCUMENTS[key].pages))


def page_text(key: str, page: int) -> str:
    return squash(DOCUMENTS[key].pages[page - 1])


def test_ids_and_keys_are_unique() -> None:
    assert len(set(CASE_IDS)) == len(CASE_IDS)
    assert len(DOCUMENTS) == len(CORPUS)
    assert len({document.filename for document in CORPUS}) == len(CORPUS)


def test_the_collection_has_the_sizes_the_report_promises() -> None:
    assert len(CORPUS) == 8
    assert sum(len(document.pages) for document in CORPUS) == 14
    assert len(ANSWERABLE) == 12
    assert len(UNANSWERABLE) == 5


def test_document_types_are_known_and_pages_are_not_blank() -> None:
    for document in CORPUS:
        assert document.document_type in DOCUMENT_TYPES
        assert document.pages
        assert all(page.strip() for page in document.pages)


@pytest.mark.parametrize("document", CORPUS, ids=[d.key for d in CORPUS])
def test_every_page_becomes_exactly_one_search_chunk(document) -> None:  # type: ignore[no-untyped-def]
    chunks = chunk_pages(dict(enumerate(document.pages, start=1)))

    assert [chunk.page_start for chunk in chunks] == list(range(1, len(document.pages) + 1))


@pytest.mark.parametrize("case", ANSWERABLE, ids=[c.case_id for c in ANSWERABLE])
def test_the_expected_place_exists(case: QuestionCase) -> None:
    assert case.expected_document in DOCUMENTS
    assert case.expected_page is not None
    assert 1 <= case.expected_page <= len(DOCUMENTS[case.expected_document].pages)


@pytest.mark.parametrize("case", ANSWERABLE, ids=[c.case_id for c in ANSWERABLE])
def test_the_expected_answer_words_really_are_on_the_expected_page(case: QuestionCase) -> None:
    assert case.expected_document is not None
    assert case.expected_page is not None
    assert case.answer_keys
    text = page_text(case.expected_document, case.expected_page)
    assert any(squash(key) in text for key in case.answer_keys)


@pytest.mark.parametrize("case", UNANSWERABLE, ids=[c.case_id for c in UNANSWERABLE])
def test_unanswerable_questions_carry_no_expectations_but_do_say_what_must_be_absent(
    case: QuestionCase,
) -> None:
    assert case.expected_document is None
    assert case.expected_page is None
    assert case.answer_keys == ()
    assert case.absent_together


@pytest.mark.parametrize("case", UNANSWERABLE, ids=[c.case_id for c in UNANSWERABLE])
def test_unanswerable_questions_are_genuinely_unanswerable(case: QuestionCase) -> None:
    for group in case.absent_together:
        for key in DOCUMENTS:
            text = document_text(key)
            assert not all(squash(word) in text for word in group), (
                f"{key} contains {group}: the question could be answered"
            )


@pytest.mark.parametrize("case", ANSWERABLE, ids=[c.case_id for c in ANSWERABLE])
def test_answerable_questions_make_no_absence_claims(case: QuestionCase) -> None:
    assert case.absent_together == ()


def test_the_set_contains_the_traps_we_care_about() -> None:
    tags = {tag for case in CASES for tag in case.tags}
    assert {"near_duplicate", "unanswerable", "related_documents_exist", "multi_page"} <= tags


def test_questions_fit_the_api_limits() -> None:
    for case in CASES:
        assert 3 <= len(case.question) <= 500