import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.ledger.overdue import LedgerLine, compute_overdue

BASE = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def d(value: str) -> Decimal:
    return Decimal(value)


def line(
    entry_type: str,
    amount: str,
    *,
    direction: str | None = None,
    currency: str = "INR",
    due: date | None = None,
    posted: datetime = BASE,
    line_id: uuid.UUID | None = None,
) -> LedgerLine:
    return LedgerLine(
        id=line_id or uuid.uuid4(),
        entry_type=entry_type,
        direction=direction,
        amount=d(amount),
        currency_code=currency,
        due_date=due,
        posted_at=posted,
    )


def charge(amount: str, due: date | None, **kwargs) -> LedgerLine:  # type: ignore[no-untyped-def]
    return line("charge", amount, due=due, **kwargs)


def payment(amount: str, **kwargs) -> LedgerLine:  # type: ignore[no-untyped-def]
    return line("payment", amount, **kwargs)


OCT_1 = date(2026, 10, 1)
NOV_1 = date(2026, 11, 1)


def test_no_entries_means_nothing_to_report() -> None:
    assert compute_overdue([], date(2026, 11, 5)) == []


def test_an_unpaid_charge_is_overdue_from_the_day_after_its_due_date() -> None:
    (result,) = compute_overdue([charge("100.00", OCT_1)], date(2026, 10, 2))

    assert result.overdue_amount == d("100.00")
    assert result.not_yet_due_amount == d("0.00")
    (item,) = result.overdue_charges
    assert item.due_date == OCT_1
    assert item.original_amount == d("100.00")
    assert item.unsettled_amount == d("100.00")
    assert item.days_overdue == 1
    assert result.oldest_due_date == OCT_1
    assert result.max_days_overdue == 1


def test_on_its_due_date_a_charge_is_not_yet_overdue() -> None:
    (result,) = compute_overdue([charge("100.00", OCT_1)], OCT_1)

    assert result.overdue_amount == d("0.00")
    assert result.overdue_charges == ()
    assert result.not_yet_due_amount == d("100.00")
    assert result.oldest_due_date is None
    assert result.max_days_overdue == 0


def test_a_charge_due_in_the_future_is_counted_as_not_yet_due() -> None:
    (result,) = compute_overdue([charge("100.00", date(2026, 12, 1))], date(2026, 11, 5))

    assert result.overdue_amount == d("0.00")
    assert result.not_yet_due_amount == d("100.00")


def test_the_worked_example_from_the_plan() -> None:
    # Charges of 100 due 1 October and 1 November, and a payment of 130. On 5 November: 70 is overdue.
    october = charge("100.00", OCT_1, posted=BASE + timedelta(days=1))
    november = charge("100.00", NOV_1, posted=BASE)  # posted earlier, but due later
    lines = [november, payment("130.00"), october]  # deliberately not in date order

    (result,) = compute_overdue(lines, date(2026, 11, 5))

    assert result.overdue_amount == d("70.00")
    (item,) = result.overdue_charges
    assert item.charge_id == november.id  # October was settled first
    assert item.original_amount == d("100.00")
    assert item.unsettled_amount == d("70.00")
    assert item.days_overdue == 4


def test_the_order_the_entries_are_given_in_makes_no_difference() -> None:
    lines = [
        charge("100.00", OCT_1),
        charge("100.00", NOV_1),
        payment("130.00"),
        line("adjustment", "10.00", direction="decrease"),
    ]

    forward = compute_overdue(lines, date(2026, 11, 5))
    backward = compute_overdue(list(reversed(lines)), date(2026, 11, 5))

    assert forward == backward


def test_charges_with_the_same_due_date_are_settled_in_posting_order() -> None:
    first = charge("100.00", OCT_1, posted=BASE, line_id=uuid.UUID(int=2))
    second = charge("100.00", OCT_1, posted=BASE + timedelta(days=1), line_id=uuid.UUID(int=1))

    (result,) = compute_overdue([second, first, payment("100.00")], date(2026, 10, 10))

    (item,) = result.overdue_charges
    assert item.charge_id == second.id  # the one posted later is left unsettled


def test_a_decreasing_adjustment_settles_charges_like_a_payment() -> None:
    lines = [charge("100.00", OCT_1), line("adjustment", "40.00", direction="decrease")]

    (result,) = compute_overdue(lines, date(2026, 10, 10))

    assert result.overdue_amount == d("60.00")


def test_an_increasing_adjustment_is_never_overdue_and_settles_nothing() -> None:
    lines = [
        charge("100.00", OCT_1),
        line("adjustment", "25.00", direction="increase"),  # a late fee, for example
        payment("100.00"),
    ]

    (result,) = compute_overdue(lines, date(2026, 12, 1))

    assert result.overdue_amount == d("0.00")  # the 25 is owed, but it is not "overdue"
    assert result.overdue_charges == ()


def test_a_charge_without_a_due_date_is_never_overdue_and_is_settled_last() -> None:
    undated = charge("100.00", None)
    dated = charge("100.00", OCT_1)

    (fully_paid,) = compute_overdue([undated, dated, payment("100.00")], date(2026, 12, 1))
    (half_paid,) = compute_overdue([undated, dated, payment("50.00")], date(2026, 12, 1))

    assert fully_paid.overdue_amount == d("0.00")  # the payment went to the dated charge
    assert half_paid.overdue_amount == d("50.00")
    assert [c.charge_id for c in half_paid.overdue_charges] == [dated.id]


def test_a_surplus_payment_is_ignored() -> None:
    (result,) = compute_overdue([charge("100.00", OCT_1), payment("500.00")], date(2026, 12, 1))

    assert result.overdue_amount == d("0.00")
    assert result.not_yet_due_amount == d("0.00")


def test_money_that_settles_older_charges_leaves_the_newest_not_yet_due() -> None:
    lines = [charge("100.00", OCT_1), charge("100.00", date(2026, 12, 1)), payment("50.00")]

    (result,) = compute_overdue(lines, date(2026, 11, 5))

    assert result.overdue_amount == d("50.00")
    assert result.not_yet_due_amount == d("100.00")


def test_currencies_are_never_mixed() -> None:
    lines = [
        charge("100.00", OCT_1, currency="INR"),
        charge("50.00", OCT_1, currency="USD"),
        payment("50.00", currency="USD"),
    ]

    inr, usd = compute_overdue(lines, date(2026, 11, 5))

    assert (inr.currency_code, inr.overdue_amount) == ("INR", d("100.00"))
    assert (usd.currency_code, usd.overdue_amount) == ("USD", d("0.00"))


def test_a_currency_with_only_payments_is_reported_with_nothing_overdue() -> None:
    (result,) = compute_overdue([payment("10.00", currency="USD")], date(2026, 11, 5))

    assert result.currency_code == "USD"
    assert result.overdue_amount == d("0.00")


def test_decimal_arithmetic_has_no_floating_point_drift() -> None:
    lines = [charge("0.30", OCT_1), payment("0.10"), payment("0.20")]

    (result,) = compute_overdue(lines, date(2026, 11, 5))

    assert result.overdue_amount == d("0.00")  # with binary floats, 0.1 + 0.2 is not 0.3


def test_several_overdue_charges_are_listed_oldest_first_with_their_own_days() -> None:
    lines = [charge("10.00", NOV_1), charge("10.00", OCT_1), payment("5.00")]

    (result,) = compute_overdue(lines, date(2026, 11, 11))

    assert [c.due_date for c in result.overdue_charges] == [OCT_1, NOV_1]
    assert [c.unsettled_amount for c in result.overdue_charges] == [d("5.00"), d("10.00")]
    assert [c.days_overdue for c in result.overdue_charges] == [41, 10]
    assert result.oldest_due_date == OCT_1
    assert result.max_days_overdue == 41
    assert result.overdue_amount == d("15.00")


def test_an_entry_kind_the_database_would_refuse_is_refused_here_too() -> None:
    with pytest.raises(ValueError, match="Unknown"):
        compute_overdue([line("refund", "1.00")], date(2026, 11, 5))
    with pytest.raises(ValueError, match="Unknown"):
        compute_overdue([line("payment", "1.00", direction="increase")], date(2026, 11, 5))


@pytest.mark.parametrize("amount", ["0.00", "-1.00", "NaN", "Infinity"])
def test_an_amount_that_is_not_above_zero_is_refused(amount: str) -> None:
    with pytest.raises(ValueError, match="above zero"):
        compute_overdue([charge(amount, OCT_1)], date(2026, 11, 5))