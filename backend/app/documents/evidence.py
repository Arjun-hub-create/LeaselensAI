"""Check that what a model says it found really is in the document."""

import unicodedata
from dataclasses import dataclass

_PUNCTUATION = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
    }
)

MIN_QUOTE_CHARS = 6  # a shorter "quote" proves almost nothing


def squash(text: str) -> str:
    """Make text comparable: standard character forms, straight quotes, one space, lower case."""
    text = unicodedata.normalize("NFKC", text).translate(_PUNCTUATION)
    return " ".join(text.split()).casefold()


@dataclass(frozen=True)
class EvidenceResult:
    ok: bool
    page_number: int | None
    problems: tuple[str, ...] = ()  # why it failed. Stable codes, never document text.
    notes: tuple[str, ...] = ()  # non-fatal facts, for example that the page was corrected


def _failed(code: str, page_number: int | None = None) -> EvidenceResult:
    return EvidenceResult(ok=False, page_number=page_number, problems=(code,))


def pages_containing(quote: str, pages: dict[int, str]) -> list[int]:
    needle = squash(quote)
    return sorted(number for number, text in pages.items() if needle in squash(text))


def verify_evidence(
    *,
    value: str,
    quote: str | None,
    claimed_page: int | None,
    pages: dict[int, str],
) -> EvidenceResult:
    """Accept a field only if its quote is really on a page and the value is inside the quote.

    pages maps a 1-based page number to that page's text.
    """
    if quote is None or not quote.strip():
        return _failed("QUOTE_MISSING")
    if not squash(value):
        return _failed("VALUE_MISSING")
    needle = squash(quote)
    if len(needle) < MIN_QUOTE_CHARS:
        return _failed("QUOTE_TOO_SHORT")

    found = pages_containing(quote, pages)
    if not found:
        return _failed("QUOTE_NOT_IN_DOCUMENT")

    notes: tuple[str, ...] = ()
    if claimed_page in found:
        page_number = claimed_page
    elif len(found) == 1:
        page_number = found[0]  # the model named the wrong page, but the quote is on exactly one
        notes = ("PAGE_CORRECTED",)
    else:
        return _failed("QUOTE_ON_SEVERAL_PAGES")

    if squash(value) not in needle:
        return _failed("VALUE_NOT_IN_QUOTE", page_number)
    return EvidenceResult(ok=True, page_number=page_number, notes=notes)