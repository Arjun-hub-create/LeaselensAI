import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel


class _Approval(BaseModel):
    source_document_id: uuid.UUID
    days_remaining: int  # negative means it has already ended
    approved_at: datetime
    approved_by_name: str | None


class LeaseFact(_Approval):
    id: uuid.UUID
    lease_reference: str
    start_date: date
    end_date: date
    notice_period_days: int | None
    rent_amount: Decimal  # sent as a string such as "42000.00"
    currency_code: str


class InsuranceFact(_Approval):
    id: uuid.UUID
    policy_number: str
    provider_name: str
    coverage_start_date: date
    coverage_end_date: date
    coverage_summary: str | None


class ComplianceFact(_Approval):
    id: uuid.UUID
    record_type: str
    reference_number: str
    issued_at: date
    expires_at: date


class PropertyFacts(BaseModel):
    as_of: date
    leases: list[LeaseFact]
    insurance_policies: list[InsuranceFact]
    compliance_records: list[ComplianceFact]