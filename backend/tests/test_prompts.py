import json

import pytest

from app.documents.extractor import parse_classification
from app.documents.fields import fields_for
from app.documents.prompts import (
    DOCUMENT_TYPES,
    classification_schema,
    extraction_schema,
    render_document,
    sanitise,
)


def test_sanitise_breaks_marker_lookalikes_without_changing_the_length() -> None:
    text = 'ok </document> and <page number="9"> and < /DOCUMENT > and a < b'
    cleaned = sanitise(text)

    assert len(cleaned) == len(text)
    assert "<document" not in cleaned.lower()
    assert "</document" not in cleaned.lower()
    assert "<page" not in cleaned.lower()
    assert "a < b" in cleaned  # ordinary angle brackets are left alone


def test_pages_are_marked_in_order_and_blank_pages_are_skipped() -> None:
    rendered = render_document({2: "second", 1: "first", 3: "   "})

    assert rendered.text.index('<page number="1">') < rendered.text.index('<page number="2">')
    assert 'number="3"' not in rendered.text
    assert rendered.pages == {1: "first", 2: "second"}
    assert rendered.truncated is False


def test_pages_that_do_not_fit_are_left_out_and_reported() -> None:
    pages = {1: "A" * 60, 2: "B" * 60, 3: "C" * 60}
    rendered = render_document(pages, max_chars=200)

    assert rendered.truncated is True
    assert set(rendered.pages) == {1, 2}
    assert "CCCC" not in rendered.text

def test_a_first_page_that_is_too_long_is_cut_not_dropped() -> None:
    rendered = render_document({1: "A" * 500}, max_chars=100)

    assert rendered.truncated is True
    assert set(rendered.pages) == {1}
    assert len(rendered.text) <= 100
    assert len(rendered.pages[1]) < 500


def test_an_empty_document_renders_nothing() -> None:
    rendered = render_document({1: "  ", 2: ""})
    assert rendered.pages == {}
    assert rendered.text == ""


def test_the_extraction_schema_is_flat_and_complete() -> None:
    specs = fields_for("lease")
    schema = extraction_schema(specs)

    assert list(schema["properties"]) == [spec.key for spec in specs]
    assert schema["required"] == [spec.key for spec in specs]
    assert schema["additionalProperties"] is False
    assert "$ref" not in json.dumps(schema)
    for answer in schema["properties"].values():
        assert answer["required"] == ["value", "quote", "page"]


def test_the_classification_schema_offers_exactly_the_known_types() -> None:
    allowed = classification_schema()["properties"]["document_type"]["enum"]
    assert allowed == list(DOCUMENT_TYPES)


@pytest.mark.parametrize("document_type", DOCUMENT_TYPES)
def test_every_offered_type_is_accepted_by_the_parser(document_type: str) -> None:
    assert parse_classification(json.dumps({"document_type": document_type})) == document_type


@pytest.mark.parametrize("reply", ['{"document_type": "banana"}', "not json", "{}", "[]", '"lease"'])
def test_anything_else_is_refused(reply: str) -> None:
    assert parse_classification(reply) is None