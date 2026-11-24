import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel

ExpiryKind = Literal["lease", "insurance_policy", "compliance_certificate"]


class ExpiryItem(BaseModel):
    kind: ExpiryKind
    record_id: uuid.UUID
    document_id: uuid.UUID
    property_id: uuid.UUID | None
    property_name: str | None
    title: str
    reference: str
    expires_on: date
    days_remaining: int


class ExpiryList(BaseModel):
    as_of: date
    within_days: int
    items: list[ExpiryItem]