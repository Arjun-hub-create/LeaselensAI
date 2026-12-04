"""Add FICTIONAL ledger entries (rent charges and payments) to five demo properties.

Run from the backend folder:  python -m app.cli.seed_ledger
Safe to run more than once: a property that already has any ledger entry is skipped, so nothing is
duplicated or changed. Dates are relative to today, so the data always looks recent.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.cli.seed import WORKSPACE_SLUG
from app.db.session import get_session_factory
from app.ledger.queries import property_balances
from app.models import Property, PropertyLedgerEntry, Workspace

CURRENCY = "INR"
MONTHS = (2, 1, 0)  # rent was charged this many months ago


@dataclass(frozen=True)
class Plan:
    rent: Decimal
    payments: dict[int, Decimal]  # months back -> amount paid
    adjustments: tuple[tuple[int, str, Decimal, str], ...] = ()  # months back, direction, amount, note


# Everything here is invented. PROP-006 gets no entries, so an empty ledger can be tried too.
PLANS: dict[str, Plan] = {
    "PROP-001": Plan(Decimal("42000.00"), {2: Decimal("42000.00"), 1: Decimal("42000.00")}),
    "PROP-002": Plan(Decimal("38500.00"), {2: Decimal("38500.00")}),
    "PROP-003": Plan(Decimal("52000.00"), {2: Decimal("52000.00"), 1: Decimal("30000.00")}),
    "PROP-004": Plan(
        Decimal("29500.00"),
        {2: Decimal("29500.00"), 1: Decimal("29500.00")},
        ((1, "increase", Decimal("1500.00"), "Late payment fee (fictional)"),),
    ),
    "PROP-005": Plan(
        Decimal("185000.00"),
        {2: Decimal("185000.00"), 1: Decimal("185000.00")},
        ((1, "decrease", Decimal("5000.00"), "Maintenance credit (fictional)"),),
    ),
}


def first_of_month(today: date, months_back: int) -> date:
    year, month = today.year, today.month - months_back
    while month < 1:
        month += 12
        year -= 1
    return date(year, month, 1)


def at(day: date, hour: int) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=UTC)


def entries_for(workspace_id, property_id, code: str, plan: Plan, today: date) -> list[PropertyLedgerEntry]:  # type: ignore[no-untyped-def]
    common = {"workspace_id": workspace_id, "property_id": property_id, "currency_code": CURRENCY, "is_demo": True}
    entries: list[PropertyLedgerEntry] = []
    for months_back in MONTHS:
        due = first_of_month(today, months_back)
        entries.append(
            PropertyLedgerEntry(
                **common,
                entry_type="charge",
                amount=plan.rent,
                due_date=due,
                posted_at=at(due, 9),
                reference=f"{code}-RENT-{due:%Y%m}",
                description=f"Monthly rent for {due:%B %Y}",
            )
        )
    for months_back, amount in plan.payments.items():
        due = first_of_month(today, months_back)
        entries.append(
            PropertyLedgerEntry(
                **common,
                entry_type="payment",
                amount=amount,
                posted_at=at(due + timedelta(days=3), 11),
                reference=f"{code}-PAY-{due:%Y%m}",
                description="Rent payment received (fictional)",
            )
        )
    for months_back, direction, amount, note in plan.adjustments:
        posted = first_of_month(today, months_back) + timedelta(days=10)
        entries.append(
            PropertyLedgerEntry(
                **common,
                entry_type="adjustment",
                direction=direction,
                amount=amount,
                posted_at=at(posted, 9),
                reference=f"{code}-ADJ-{posted:%Y%m%d}",
                description=note,
            )
        )
    return entries


def main() -> None:
    today = date.today()
    with get_session_factory()() as db:
        workspace = db.execute(
            select(Workspace).where(Workspace.slug == WORKSPACE_SLUG)
        ).scalar_one_or_none()
        if workspace is None:
            print("The demo workspace does not exist. Run the seed command first.")
            return

        by_code = {
            prop.property_code: prop.id
            for prop in db.execute(
                select(Property).where(Property.workspace_id == workspace.id)
            ).scalars()
        }
        seeded: list[tuple[str, object]] = []
        for code, plan in PLANS.items():
            property_id = by_code.get(code)
            if property_id is None:
                print(f"{code}: no such property, skipped. Run: python -m app.cli.seed_properties")
                continue
            existing = db.execute(
                select(func.count())
                .select_from(PropertyLedgerEntry)
                .where(
                    PropertyLedgerEntry.workspace_id == workspace.id,
                    PropertyLedgerEntry.property_id == property_id,
                )
            ).scalar_one()
            if existing:
                print(f"{code}: already has {existing} ledger entries, skipped.")
                continue
            db.add_all(entries_for(workspace.id, property_id, code, plan, today))
            seeded.append((code, property_id))
        db.commit()

        for code, property_id in seeded:
            for balance in property_balances(db, workspace.id, property_id):  # type: ignore[arg-type]
                print(f"{code}: balance owed {balance.balance_owed} {balance.currency_code}")
    print(f"Added ledger entries to {len(seeded)} propert{'y' if len(seeded) == 1 else 'ies'}.")


if __name__ == "__main__":
    main()