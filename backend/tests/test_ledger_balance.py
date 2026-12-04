from decimal import Decimal

import pytest

from app.ledger.balance import balances_from_totals


def d(value: str) -> Decimal:
    return Decimal(value)


def test_no_entries_means_no_balances() -> None:
    assert balances_from_totals([]) == []


def test_every_kind_of_entry_is_combined_with_the_right_sign() -> None:
    rows = [
        ("INR", "charge", None, d("100.00")),
        ("INR", "payment", None, d("40.00")),
        ("INR", "adjustment", "increase", d("5.00")),
        ("INR", "adjustment", "decrease", d("2.00")),
    ]

    (balance,) = balances_from_totals(rows)

    assert balance.currency_code == "INR"
    assert balance.charges == d("100.00")
    assert balance.payments == d("40.00")
    assert balance.adjustments_increase == d("5.00")
    assert balance.adjustments_decrease == d("2.00")
    assert balance.balance_owed == d("63.00")  # 100 - 40 + 5 - 2


def test_kinds_that_are_missing_count_as_zero() -> None:
    (balance,) = balances_from_totals([("INR", "charge", None, d("10.00"))])

    assert balance.payments == d("0.00")
    assert balance.adjustments_increase == d("0.00")
    assert balance.adjustments_decrease == d("0.00")
    assert balance.balance_owed == d("10.00")


def test_overpaying_gives_a_negative_balance_meaning_credit() -> None:
    rows = [("INR", "charge", None, d("10.00")), ("INR", "payment", None, d("25.00"))]

    (balance,) = balances_from_totals(rows)

    assert balance.balance_owed == d("-15.00")


def test_currencies_are_never_mixed_and_come_out_in_alphabetical_order() -> None:
    rows = [
        ("USD", "charge", None, d("50.00")),
        ("INR", "charge", None, d("100.00")),
        ("USD", "payment", None, d("20.00")),
    ]

    inr, usd = balances_from_totals(rows)

    assert (inr.currency_code, inr.balance_owed) == ("INR", d("100.00"))
    assert (usd.currency_code, usd.balance_owed) == ("USD", d("30.00"))


def test_the_same_kind_given_twice_is_added_together() -> None:
    rows = [("INR", "charge", None, d("10.00")), ("INR", "charge", None, d("2.50"))]

    (balance,) = balances_from_totals(rows)

    assert balance.charges == d("12.50")


def test_decimal_arithmetic_has_no_floating_point_drift() -> None:
    rows = [("INR", "charge", None, d("0.10")), ("INR", "charge", None, d("0.20"))]

    (balance,) = balances_from_totals(rows)

    assert balance.balance_owed == d("0.30")  # with binary floats, 0.1 + 0.2 is 0.30000000000000004


@pytest.mark.parametrize(
    ("entry_type", "direction"),
    [("refund", None), ("charge", "increase"), ("payment", "decrease"), ("adjustment", None)],
)
def test_an_entry_kind_the_database_would_refuse_is_refused_here_too(
    entry_type: str, direction: str | None
) -> None:
    with pytest.raises(ValueError, match="Unknown"):
        balances_from_totals([("INR", entry_type, direction, d("1.00"))])


@pytest.mark.parametrize("bad", [d("-1.00"), d("NaN"), d("Infinity")])
def test_a_total_that_is_negative_or_not_a_number_is_refused(bad: Decimal) -> None:
    with pytest.raises(ValueError, match="not be negative"):
        balances_from_totals([("INR", "charge", None, bad)])