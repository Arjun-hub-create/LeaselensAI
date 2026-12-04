import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EntryType = Literal["charge", "payment", "adjustment"]
Direction = Literal["increase", "decrease"]

CURRENCY_PATTERN = r"^[A-Za-z]{3}$"
MAX_AMOUNT = Decimal("999999999999.99")  # the largest value a NUMERIC(14,2) column can hold


class LedgerEntryCreate(BaseModel):
    """What a client may send. There is no workspace, property or time here: the server decides those."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    entry_type: EntryType
    direction: Direction | None = None  # required for an adjustment, forbidden otherwise
    amount: Decimal = Field(gt=0, le=MAX_AMOUNT, max_digits=14, decimal_places=2)
    currency_code: str = Field(pattern=CURRENCY_PATTERN)
    due_date: date | None = None
    reference: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, min_length=1, max_length=2000)

    @field_validator("currency_code")
    @classmethod
    def uppercase_currency(cls, value: str) -> str:
        return value.upper()

    @model_validator(mode="after")
    def direction_matches_type(self) -> "LedgerEntryCreate":
        if self.entry_type == "adjustment" and self.direction is None:
            raise ValueError("An adjustment must say whether it increases or decreases the balance.")
        if self.entry_type != "adjustment" and self.direction is not None:
            raise ValueError("Only an adjustment has a direction.")
        return self


class LedgerEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    property_id: uuid.UUID
    entry_type: str
    direction: str | None
    amount: Decimal  # sent as a string such as "42000.00", so no precision is lost
    currency_code: str
    due_date: date | None
    posted_at: datetime
    reference: str | None
    description: str | None
    is_demo: bool


class LedgerPage(BaseModel):
    items: list[LedgerEntryOut]
    total: int
    limit: int
    offset: int


class BalanceOut(BaseModel):
    currency_code: str
    charges: Decimal
    payments: Decimal
    adjustments_increase: Decimal
    adjustments_decrease: Decimal
    balance_owed: Decimal  # negative means the tenant is in credit


class BalanceList(BaseModel):
    property_id: uuid.UUID
    balances: list[BalanceOut]