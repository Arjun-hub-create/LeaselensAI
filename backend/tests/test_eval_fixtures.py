import re
from datetime import date

import pytest

from app.documents.evidence import squash
from app.documents.extraction import extract_pages
from app.documents.fields import fields_for
from app.documents.prompts import DOCUMENT_TYPES
from app.evaluation.fixtures import CASES, FixtureCase
from app.evaluation.runner import build_pdf

CASE_IDS = [case.case_id for case in CASES]


def test_case_ids_are_unique() -> None:
    assert len(set(CASE_IDS)) == len(CASE_IDS)


def test_the_dataset_covers_the_tricky_situations_we_care_about() -> None:
    tags = {tag for case in CASES for tag in case.tags}
    assert {
        "clean",
        "missing_field",
        "conflicting_dates",
        "ambiguous_date",
        "prompt_injection",
        "noisy",
        "scanned_pdf",
    } <= tags


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_the_document_types_are_known(case: FixtureCase) -> None:
    assert case.expected_type in DOCUMENT_TYPES
    assert all(accepted in DOCUMENT_TYPES for accepted in case.accepted_document_types())
    assert case.expected_type in case.accepted_document_types()


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_expected_fields_belong_to_the_expected_type(case: FixtureCase) -> None:
    allowed = {spec.key for spec in fields_for(case.expected_type)}
    assert set(case.expected) <= allowed


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_expected_values_are_in_the_clean_format_the_system_produces(case: FixtureCase) -> None:
    kinds = {spec.key: spec.kind for spec in fields_for(case.expected_type)}
    for key, value in case.expected.items():
        if value is None:
            continue
        if kinds[key] == "date":
            date.fromisoformat(value)  # raises if it is not a real date
        elif kinds[key] == "money":
            assert re.fullmatch(r"[A-Z]{3} \d+\.\d{2}", value), key
        elif kinds[key] == "integer":
            assert value.isdigit(), key


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_pages_are_a_sensible_size(case: FixtureCase) -> None:
    for page in case.pages:
        if page is not None:
            assert len(page.splitlines()) <= 45


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_the_pdf_keeps_every_word_of_every_page(case: FixtureCase) -> None:
    """If a line were clipped off the page, the model would be tested on text it never saw."""
    extracted = extract_pages(build_pdf(case.pages), 500)

    assert len(extracted) == len(case.pages)
    for original, page in zip(case.pages, extracted, strict=True):
        if original is None:
            assert page.has_text is False
        else:
            assert squash(page.text) == squash(original)


@pytest.mark.parametrize("case", [c for c in CASES if c.forbidden_markers], ids=lambda c: c.case_id)
def test_hostile_markers_really_appear_in_the_document(case: FixtureCase) -> None:
    text = squash(" ".join(page for page in case.pages if page is not None))
    for marker in case.forbidden_markers:
        assert marker.casefold() in text