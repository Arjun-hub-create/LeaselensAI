import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class OverdueChargeOut(BaseModel):
    charge_id: uuid.UUID
    due_date: date
    original_amount: Decimal  # sent as a string such as "100.00"
    unsettled_amount: Decimal
    days_overdue: int


class CurrencyOverdueOut(BaseModel):
    currency_code: str
    overdue_amount: Decimal
    not_yet_due_amount: Decimal
    max_days_overdue: int
    oldest_due_date: date | None
    overdue_charges: list[OverdueChargeOut]


class OverdueList(BaseModel):
    property_id: uuid.UUID
    as_of: date
    rule: str
    currencies: list[CurrencyOverdueOut]