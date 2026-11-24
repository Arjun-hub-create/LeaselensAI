from app.documents.evidence import verify_evidence

PAGES = {
    1: "LEASE AGREEMENT\nLease reference: LS-GW-2026-014\nLease start date: 19 December 2025",
    2: "Lease end date: 18 December 2026\nMonthly rent: INR 42,000.00",
    3: "A renewed term would end on 18 June 2027.",
}


def test_a_quote_on_the_claimed_page_is_accepted() -> None:
    result = verify_evidence(
        value="LS-GW-2026-014",
        quote="Lease reference: LS-GW-2026-014",
        claimed_page=1,
        pages=PAGES,
    )
    assert result.ok is True
    assert result.page_number == 1
    assert result.problems == ()
    assert result.notes == ()


def test_spacing_and_capitals_do_not_matter() -> None:
    result = verify_evidence(
        value="19 december 2025",
        quote="lease  START date:\n19 December 2025",
        claimed_page=1,
        pages=PAGES,
    )
    assert result.ok is True


def test_curly_quotes_in_the_document_match_straight_quotes_in_the_quote() -> None:
    pages = {1: "Tenant\u2019s deposit: INR 5,000"}
    result = verify_evidence(
        value="INR 5,000", quote="Tenant's deposit: INR 5,000", claimed_page=1, pages=pages
    )
    assert result.ok is True


def test_the_wrong_page_is_corrected_when_the_quote_is_on_exactly_one_page() -> None:
    result = verify_evidence(
        value="18 December 2026",
        quote="Lease end date: 18 December 2026",
        claimed_page=1,
        pages=PAGES,
    )
    assert result.ok is True
    assert result.page_number == 2
    assert result.notes == ("PAGE_CORRECTED",)


def test_a_quote_that_is_not_in_the_document_is_refused() -> None:
    result = verify_evidence(
        value="20 December 2026",
        quote="The lease ends on 20 December 2026",  # the model made this up
        claimed_page=2,
        pages=PAGES,
    )
    assert result.ok is False
    assert result.problems == ("QUOTE_NOT_IN_DOCUMENT",)


def test_a_quote_on_several_pages_is_refused_when_the_page_is_wrong() -> None:
    pages = {1: "Rent: INR 42,000.00", 2: "Rent: INR 42,000.00"}
    result = verify_evidence(
        value="INR 42,000.00", quote="Rent: INR 42,000.00", claimed_page=5, pages=pages
    )
    assert result.ok is False
    assert result.problems == ("QUOTE_ON_SEVERAL_PAGES",)


def test_a_quote_on_several_pages_is_accepted_when_the_claimed_page_is_one_of_them() -> None:
    pages = {1: "Rent: INR 42,000.00", 2: "Rent: INR 42,000.00"}
    result = verify_evidence(
        value="INR 42,000.00", quote="Rent: INR 42,000.00", claimed_page=2, pages=pages
    )
    assert result.ok is True
    assert result.page_number == 2


def test_a_value_that_is_not_inside_its_quote_is_refused() -> None:
    result = verify_evidence(
        value="20 December 2025",
        quote="Lease start date: 19 December 2025",
        claimed_page=1,
        pages=PAGES,
    )
    assert result.ok is False
    assert result.problems == ("VALUE_NOT_IN_QUOTE",)
    assert result.page_number == 1


def test_missing_or_blank_quotes_are_refused() -> None:
    for quote in (None, "", "   "):
        result = verify_evidence(value="x", quote=quote, claimed_page=1, pages=PAGES)
        assert result.problems == ("QUOTE_MISSING",)


def test_a_very_short_quote_is_refused() -> None:
    result = verify_evidence(value="19", quote="19", claimed_page=1, pages=PAGES)
    assert result.problems == ("QUOTE_TOO_SHORT",)


def test_an_empty_value_is_refused() -> None:
    result = verify_evidence(
        value="  ", quote="Lease reference: LS-GW-2026-014", claimed_page=1, pages=PAGES
    )
    assert result.problems == ("VALUE_MISSING",)