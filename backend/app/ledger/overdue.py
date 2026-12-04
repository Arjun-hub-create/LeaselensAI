"""Which ledger charges are overdue. Plain code: no model and no database, so it can be tested exactly.

THE RULE (chosen by the project owner, with points 4 and 5 being my reading of the unclear cases):
1. Payments and decreasing adjustments are pooled for each currency. Currencies are never mixed.
2. The pool settles charges that have a due date, oldest due date first. Two charges with the same
   due date are settled in the order they were posted.
3. What is still unsettled on a charge is overdue from the day AFTER its due date.
4. A charge without a due date is never overdue. An increasing adjustment has no due date either, so
   it adds to the balance owed but is never overdue, and it does not settle anything.
5. If the pool is larger than all the dated charges, the surplus is ignored here.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from app.ledger.balance import KNOWN_KINDS, ZERO

OVERDUE_RULE = (
    "Payments and decreasing adjustments settle charges that have a due date, oldest due date first. "
    "What is still unsettled is overdue from the day after its due date. "
    "Charges and increasing adjustments without a due date are never overdue."
)


@dataclass(frozen=True)
class LedgerLine:
    id: UUID
    entry_type: str
    direction: str | None
    amount: Decimal
    currency_code: str
    due_date: date | None
    posted_at: datetime


@dataclass(frozen=True)
class OverdueCharge:
    charge_id: UUID
    due_date: date
    original_amount: Decimal
    unsettled_amount: Decimal
    days_overdue: int


@dataclass(frozen=True)
class CurrencyOverdue:
    currency_code: str
    overdue_amount: Decimal
    not_yet_due_amount: Decimal  # unsettled, on charges due today or later
    overdue_charges: tuple[OverdueCharge, ...]  # oldest due date first

    @property
    def oldest_due_date(self) -> date | None:
        return self.overdue_charges[0].due_date if self.overdue_charges else None

    @property
    def max_days_overdue(self) -> int:
        return max((charge.days_overdue for charge in self.overdue_charges), default=0)


def _one_currency(currency: str, lines: list[LedgerLine], today: date) -> CurrencyOverdue:
    pool = sum(
        (
            line.amount
            for line in lines
            if line.entry_type == "payment"
            or (line.entry_type == "adjustment" and line.direction == "decrease")
        ),
        ZERO,
    )
    dated = sorted(
        (line for line in lines if line.entry_type == "charge" and line.due_date is not None),
        key=lambda line: (line.due_date or date.max, line.posted_at, str(line.id)),
    )

    overdue_charges: list[OverdueCharge] = []
    overdue_total = ZERO
    not_yet_due = ZERO
    for charge in dated:
        applied = min(pool, charge.amount)
        pool -= applied
        unsettled = charge.amount - applied
        if unsettled <= 0 or charge.due_date is None:
            continue
        if charge.due_date < today:
            overdue_total += unsettled
            overdue_charges.append(
                OverdueCharge(
                    charge_id=charge.id,
                    due_date=charge.due_date,
                    original_amount=charge.amount,
                    unsettled_amount=unsettled,
                    days_overdue=(today - charge.due_date).days,
                )
            )
        else:
            not_yet_due += unsettled

    return CurrencyOverdue(
        currency_code=currency,
        overdue_amount=overdue_total,
        not_yet_due_amount=not_yet_due,
        overdue_charges=tuple(overdue_charges),
    )


def compute_overdue(lines: Iterable[LedgerLine], today: date) -> list[CurrencyOverdue]:
    """One result for each currency that appears in the ledger, in alphabetical order."""
    by_currency: dict[str, list[LedgerLine]] = defaultdict(list)
    for line in lines:
        if (line.entry_type, line.direction) not in KNOWN_KINDS:
            raise ValueError("Unknown ledger entry kind.")
        if not line.amount.is_finite() or line.amount <= 0:
            raise ValueError("A ledger amount must be a finite number above zero.")
        by_currency[line.currency_code].append(line)
    return [_one_currency(code, group, today) for code, group in sorted(by_currency.items())]