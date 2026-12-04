"""Ledger arithmetic. Plain code with no model and no database, so it can be tested exactly.

balance owed = charges - payments + increasing adjustments - decreasing adjustments,
worked out separately for each currency. A negative balance means the tenant is in credit.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

ZERO = Decimal("0.00")

# The only (entry_type, direction) pairs the database allows.
KNOWN_KINDS = frozenset(
    {
        ("charge", None),
        ("payment", None),
        ("adjustment", "increase"),
        ("adjustment", "decrease"),
    }
)


@dataclass(frozen=True)
class CurrencyBalance:
    currency_code: str
    charges: Decimal
    payments: Decimal
    adjustments_increase: Decimal
    adjustments_decrease: Decimal

    @property
    def balance_owed(self) -> Decimal:
        return self.charges - self.payments + self.adjustments_increase - self.adjustments_decrease


def balances_from_totals(
    rows: Iterable[tuple[str, str, str | None, Decimal]],
) -> list[CurrencyBalance]:
    """rows are (currency, entry_type, direction, total amount). Returns one balance per currency."""
    buckets: dict[str, dict[tuple[str, str | None], Decimal]] = {}
    for currency, entry_type, direction, total in rows:
        if (entry_type, direction) not in KNOWN_KINDS:
            raise ValueError("Unknown ledger entry kind.")
        if not total.is_finite() or total < 0:
            raise ValueError("A ledger total must be finite and must not be negative.")
        bucket = buckets.setdefault(currency, {})
        key = (entry_type, direction)
        bucket[key] = bucket.get(key, ZERO) + total

    return [
        CurrencyBalance(
            currency_code=currency,
            charges=bucket.get(("charge", None), ZERO),
            payments=bucket.get(("payment", None), ZERO),
            adjustments_increase=bucket.get(("adjustment", "increase"), ZERO),
            adjustments_decrease=bucket.get(("adjustment", "decrease"), ZERO),
        )
        for currency, bucket in sorted(buckets.items())
    ]