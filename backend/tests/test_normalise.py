import pytest

from app.documents.normalise import (
    normalise_date,
    normalise_integer,
    normalise_money,
    normalise_text,
    normalise_value,
)

RUPEE = "\u20b9"
EURO = "\u20ac"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("30 June 2027", "2027-06-30"),
        ("30 Jun 2027", "2027-06-30"),
        ("June 30, 2027", "2027-06-30"),
        ("30th June, 2027", "2027-06-30"),
        ("1st July 2026", "2026-07-01"),
        ("2027-06-30", "2027-06-30"),
        ("30/06/2027", "2027-06-30"),
        ("30-06-2027", "2027-06-30"),
        ("30.06.2027", "2027-06-30"),
        ("06/30/2027", "2027-06-30"),
        ("5/5/2027", "2027-05-05"),
        ("  30 JUNE 2027. ", "2027-06-30"),
        ("29 February 2028", "2028-02-29"),
        ("Sept 3 2026", "2026-09-03"),
    ],
)
def test_dates_are_normalised(raw: str, expected: str) -> None:
    assert normalise_date(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "03/04/2027",  # 3 April or 4 March: ambiguous
        "31 February 2027",
        "29 February 2027",  # 2027 is not a leap year
        "30 Foo 2027",
        "2027",
        "",
        "next Tuesday",
        "30/06/27",  # two-digit year
        "30 June 1800",
        "13/13/2027",
        "30 June 2027 to 30 June 2028",  # two dates, not one
    ],
)
def test_unclear_dates_are_refused(raw: str) -> None:
    assert normalise_date(raw) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("INR 42,000.00", "INR 42000.00"),
        (f"{RUPEE}42,000", "INR 42000.00"),
        ("Rs. 1,20,000/-", "INR 120000.00"),
        ("GBP 1,250.50", "GBP 1250.50"),
        ("42000 INR", "INR 42000.00"),
        ("INR 42,000 per month", "INR 42000.00"),
        (f"{EURO}900", "EUR 900.00"),
        ("inr 42000.5", "INR 42000.50"),
    ],
)
def test_money_is_normalised(raw: str, expected: str) -> None:
    assert normalise_money(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "42,000",  # no currency
        "$500",  # "$" can mean several currencies
        "INR 0",
        "INR 12.345",  # more than two decimal places
        "INR 42,000 and INR 5,000",  # two amounts
        "INR 100 or GBP 100",  # two currencies
        "INR 100-200",  # a range
        "INR -500",  # negative
        "",
        "rent is due monthly",
    ],
)
def test_unclear_money_is_refused(raw: str) -> None:
    assert normalise_money(raw) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("60", "60"),
        ("60 days", "60"),
        ("Ninety (90) days", "90"),
        ("0", "0"),
        ("90 days' notice", "90"),
    ],
)
def test_day_counts_are_normalised(raw: str, expected: str) -> None:
    assert normalise_integer(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["2 months", "4 weeks", "one year", "sixty days", "60 or 90 days", "5000 days", "-30 days", ""],
)
def test_unclear_day_counts_are_refused(raw: str) -> None:
    assert normalise_integer(raw) is None


def test_text_has_its_spacing_tidied() -> None:
    assert normalise_text("  Example   Mutual\n Insurance ") == "Example Mutual Insurance"
    assert normalise_text("   ") is None


def test_normalise_value_picks_the_rule_for_the_field_kind() -> None:
    assert normalise_value("date", "30 June 2027") == "2027-06-30"
    assert normalise_value("money", "INR 5,000") == "INR 5000.00"
    assert normalise_value("integer", "60 days") == "60"
    assert normalise_value("text", " POL-1 ") == "POL-1"
    assert normalise_value("date", None) is None
    assert normalise_value("date", "not a date") is None