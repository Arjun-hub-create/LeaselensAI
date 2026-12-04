import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.ledger.overdue import CurrencyOverdue, OverdueCharge
from app.workflows.reminders import (
    MAX_LISTED_CHARGES,
    ReminderDraftPayload,
    build_reminder_payload,
    long_date,
    money,
)

AS_OF = date(2026, 11, 16)
PROPERTY_ID = uuid.uuid4()


def charge(due: date, unsettled: str, days: int) -> OverdueCharge:
    return OverdueCharge(
        charge_id=uuid.uuid4(),
        due_date=due,
        original_amount=Decimal(unsettled),
        unsettled_amount=Decimal(unsettled),
        days_overdue=days,
    )


def currency(code: str, *charges: OverdueCharge) -> CurrencyOverdue:
    return CurrencyOverdue(
        currency_code=code,
        overdue_amount=sum((c.unsettled_amount for c in charges), Decimal("0.00")),
        not_yet_due_amount=Decimal("0.00"),
        overdue_charges=tuple(charges),
    )


def build(*overdue: CurrencyOverdue, lease_reference: str | None = None, lease_document_id=None):  # type: ignore[no-untyped-def]
    return build_reminder_payload(
        property_id=PROPERTY_ID,
        property_name="Greenwood Residency",
        workspace_name="Northstar Property Group",
        lease_reference=lease_reference,
        lease_document_id=lease_document_id,
        overdue=overdue,
        as_of=AS_OF,
    )


def test_a_draft_names_the_property_the_amounts_and_the_dates() -> None:
    october = charge(date(2026, 10, 1), "42000.00", 46)

    payload = build(currency("INR", october))

    assert payload.subject == "Payment reminder: Greenwood Residency"
    assert payload.property_id == PROPERTY_ID
    assert payload.property_name == "Greenwood Residency"
    assert payload.as_of == AS_OF
    assert "Dear tenant," in payload.body
    assert "Greenwood Residency" in payload.body
    assert "16 November 2026" in payload.body
    assert "- INR 42,000.00 was due on 1 October 2026 (46 days overdue)" in payload.body
    assert "Total overdue: INR 42,000.00" in payload.body
    assert payload.body.endswith("Kind regards,\nNorthstar Property Group")
    assert "ignore this message" in payload.body  # in case they have already paid


def test_the_draft_records_where_its_numbers_came_from() -> None:
    first = charge(date(2026, 10, 1), "100.00", 46)
    second = charge(date(2026, 11, 1), "50.00", 15)

    payload = build(currency("INR", first, second))

    assert payload.source_ledger_entry_ids == [first.charge_id, second.charge_id]
    (item,) = payload.overdue
    assert item.currency_code == "INR"
    assert item.overdue_amount == Decimal("150.00")
    assert item.oldest_due_date == date(2026, 10, 1)
    assert item.max_days_overdue == 46
    assert [c.ledger_entry_id for c in item.charges] == [first.charge_id, second.charge_id]


def test_it_is_marked_as_made_by_a_workflow_with_no_model() -> None:
    payload = build(currency("INR", charge(date(2026, 10, 1), "1.00", 1)))

    assert payload.generated_by == "workflow"
    assert payload.model is None
    assert payload.prompt_version is None


def test_a_lease_is_mentioned_and_recorded_when_there_is_one() -> None:
    document_id = uuid.uuid4()

    with_lease = build(
        currency("INR", charge(date(2026, 10, 1), "1.00", 1)),
        lease_reference="LS-GW-2026-014",
        lease_document_id=document_id,
    )
    without_lease = build(currency("INR", charge(date(2026, 10, 1), "1.00", 1)))

    assert "(lease LS-GW-2026-014)" in with_lease.body
    assert with_lease.source_document_ids == [document_id]
    assert "(lease " not in without_lease.body.lower()
    assert without_lease.source_document_ids == []


def test_each_currency_gets_its_own_total() -> None:
    payload = build(
        currency("INR", charge(date(2026, 10, 1), "100.00", 46)),
        currency("USD", charge(date(2026, 10, 5), "20.00", 42)),
    )

    assert "Total overdue: INR 100.00" in payload.body
    assert "Total overdue: USD 20.00" in payload.body
    assert [item.currency_code for item in payload.overdue] == ["INR", "USD"]


def test_a_currency_with_nothing_overdue_is_left_out() -> None:
    payload = build(currency("USD"), currency("INR", charge(date(2026, 10, 1), "100.00", 46)))

    assert [item.currency_code for item in payload.overdue] == ["INR"]
    assert "USD" not in payload.body


def test_nothing_overdue_means_no_draft() -> None:
    with pytest.raises(ValueError, match="Nothing is overdue"):
        build(currency("INR"))
    with pytest.raises(ValueError, match="Nothing is overdue"):
        build()


def test_a_long_list_of_charges_is_cut_short_but_all_are_recorded() -> None:
    charges = [charge(date(2026, 1, index + 1), "10.00", 300 - index) for index in range(MAX_LISTED_CHARGES + 3)]

    payload = build(currency("INR", *charges))

    assert payload.body.count("was due on") == MAX_LISTED_CHARGES
    assert "and 3 more overdue charges" in payload.body
    assert len(payload.source_ledger_entry_ids) == MAX_LISTED_CHARGES + 3  # the record stays complete
    assert "Total overdue: INR 130.00" in payload.body  # the total covers every charge


def test_a_single_day_is_not_pluralised() -> None:
    payload = build(currency("INR", charge(date(2026, 11, 15), "10.00", 1)))

    assert "(1 day overdue)" in payload.body


def test_the_payload_survives_being_saved_and_read_back() -> None:
    payload = build(currency("INR", charge(date(2026, 10, 1), "42000.50", 46)))

    stored = payload.model_dump(mode="json")  # what goes into the database
    again = ReminderDraftPayload.model_validate(stored)

    assert again == payload
    assert stored["overdue"][0]["overdue_amount"] == "42000.50"  # money is kept as exact text


def test_the_payload_refuses_unknown_fields_and_empty_text() -> None:
    stored = build(currency("INR", charge(date(2026, 10, 1), "1.00", 1))).model_dump(mode="json")

    with pytest.raises(ValueError):
        ReminderDraftPayload.model_validate({**stored, "extra": "x"})
    with pytest.raises(ValueError):
        ReminderDraftPayload.model_validate({**stored, "body": ""})
    with pytest.raises(ValueError):
        ReminderDraftPayload.model_validate({**stored, "overdue": []})


def test_dates_and_money_are_formatted_the_same_way_everywhere() -> None:
    assert long_date(date(2026, 1, 5)) == "5 January 2026"
    assert money("INR", Decimal("1234567.5")) == "INR 1,234,567.50"
    assert money("USD", Decimal("0.00")) == "USD 0.00"