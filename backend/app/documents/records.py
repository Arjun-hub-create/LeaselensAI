"""Turn the approved values of a reviewed document into a trusted record.

Only approved or corrected values are ever used. Pending and rejected values are treated as
missing. The rules here are plain code, never a model's opinion.
"""

from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID

from app.models import (
    ComplianceRecord,
    Document,
    ExtractedField,
    InsurancePolicy,
    Lease,
)

DECIDED = ("approved", "corrected")
MAX_AMOUNT = Decimal("999999999999.99")  # the largest value a NUMERIC(14,2) column can hold
MAX_SUMMARY_CHARS = 2000


class RecordError(Exception):
    """A problem with the approved values. The message is written to be shown to a reviewer."""


def approved_values(fields: Iterable[ExtractedField]) -> dict[str, str]:
    """The clean value of every field a person approved or corrected. Nothing else."""
    return {
        field.field_key: field.normalised_value
        for field in fields
        if field.review_status in DECIDED and field.normalised_value is not None
    }


def _text(
    values: dict[str, str], key: str, label: str, limit: int, *, required: bool
) -> str | None:
    value = values.get(key)
    if value is None:
        if required:
            raise RecordError(f"{label} is missing.")
        return None
    if len(value) > limit:
        raise RecordError(f"{label} is too long. The limit is {limit} characters.")
    return value


def _date(values: dict[str, str], key: str, label: str) -> date:
    value = values.get(key)
    if value is None:
        raise RecordError(f"{label} is missing.")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise RecordError(f"{label} is not a valid date.") from None


def _money(values: dict[str, str], key: str, label: str) -> tuple[Decimal, str]:
    value = values.get(key)
    if value is None:
        raise RecordError(f"{label} is missing.")
    currency, _, amount_text = value.partition(" ")  # normalised money looks like "INR 42000.00"
    try:
        amount = Decimal(amount_text)
    except InvalidOperation:
        raise RecordError(f"{label} is not a valid amount.") from None
    if len(currency) != 3 or not amount.is_finite() or not Decimal(0) < amount <= MAX_AMOUNT:
        raise RecordError(f"{label} is outside the range this build supports.")
    return amount, currency


def _days(values: dict[str, str], key: str, label: str) -> int | None:
    value = values.get(key)
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        raise RecordError(f"{label} is not a whole number.") from None


def build_record(
    document: Document,
    values: dict[str, str],
    approver_id: UUID,
    approved_at: datetime,
) -> Lease | InsurancePolicy | ComplianceRecord | None:
    """The trusted record for this document, or None if its type has no record table."""
    if document.document_type == "lease":
        start = _date(values, "start_date", "Lease start date")
        end = _date(values, "end_date", "Lease end date")
        if end < start:
            raise RecordError("The lease end date is before its start date. Please correct one of them.")
        rent, currency = _money(values, "rent_amount", "Monthly rent")
        return Lease(
            workspace_id=document.workspace_id,
            property_id=document.property_id,
            source_document_id=document.id,
            lease_reference=_text(values, "lease_reference", "Lease reference", 120, required=True),
            start_date=start,
            end_date=end,
            notice_period_days=_days(values, "notice_period_days", "Notice period"),
            rent_amount=rent,
            currency_code=currency,
            approved_by=approver_id,
            approved_at=approved_at,
        )

    if document.document_type == "insurance_policy":
        start = _date(values, "coverage_start_date", "Coverage start date")
        end = _date(values, "coverage_end_date", "Coverage end date")
        if end < start:
            raise RecordError("The coverage end date is before its start date. Please correct one of them.")
        return InsurancePolicy(
            workspace_id=document.workspace_id,
            property_id=document.property_id,
            source_document_id=document.id,
            policy_number=_text(values, "policy_number", "Policy number", 120, required=True),
            provider_name=_text(values, "provider_name", "Insurer", 160, required=True),
            coverage_start_date=start,
            coverage_end_date=end,
            coverage_summary=_text(
                values, "coverage_summary", "Coverage summary", MAX_SUMMARY_CHARS, required=False
            ),
            approved_by=approver_id,
            approved_at=approved_at,
        )

    if document.document_type == "compliance_certificate":
        issued = _date(values, "issued_at", "Issue date")
        expires = _date(values, "expires_at", "Expiry date")
        if expires < issued:
            raise RecordError("The expiry date is before the issue date. Please correct one of them.")
        return ComplianceRecord(
            workspace_id=document.workspace_id,
            property_id=document.property_id,
            source_document_id=document.id,
            record_type=_text(values, "record_type", "Record type", 160, required=True),
            reference_number=_text(values, "reference_number", "Reference number", 120, required=True),
            issued_at=issued,
            expires_at=expires,
            approved_by=approver_id,
            approved_at=approved_at,
        )

    return None  # inspection reports, "other" and "unknown" have no record table in this build