import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.documents.records import RecordError, approved_values, build_record
from app.models import (
    ComplianceRecord,
    Document,
    ExtractedField,
    InsurancePolicy,
    Lease,
)

NOW = datetime(2026, 11, 16, 12, 0, tzinfo=UTC)
APPROVER = uuid.uuid4()

LEASE_VALUES = {
    "lease_reference": "LS-GW-2026-014",
    "start_date": "2025-12-19",
    "end_date": "2026-12-18",
    "rent_amount": "INR 42000.00",
    "notice_period_days": "60",
}
INSURANCE_VALUES = {
    "policy_number": "POL-2027-0042",
    "provider_name": "Example Mutual Insurance",
    "coverage_start_date": "2026-07-01",
    "coverage_end_date": "2027-06-30",
    "coverage_summary": "Buildings and contents",
}
COMPLIANCE_VALUES = {
    "record_type": "Fire safety certificate",
    "reference_number": "FS-2026-0887",
    "issued_at": "2025-12-13",
    "expires_at": "2026-12-12",
}


def make_document(document_type: str, property_id: uuid.UUID | None = None) -> Document:
    return Document(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        property_id=property_id,
        document_type=document_type,
    )


def build(document: Document, values: dict[str, str]):
    return build_record(document, values, APPROVER, NOW)


def field(key: str, status: str, normalised: str | None) -> ExtractedField:
    return ExtractedField(field_key=key, review_status=status, normalised_value=normalised)


def test_a_lease_is_built_from_the_approved_values() -> None:
    property_id = uuid.uuid4()
    document = make_document("lease", property_id)

    record = build(document, LEASE_VALUES)

    assert isinstance(record, Lease)
    assert record.workspace_id == document.workspace_id
    assert record.property_id == property_id
    assert record.source_document_id == document.id
    assert record.lease_reference == "LS-GW-2026-014"
    assert record.start_date == date(2025, 12, 19)
    assert record.end_date == date(2026, 12, 18)
    assert record.rent_amount == Decimal("42000.00")
    assert record.currency_code == "INR"
    assert record.notice_period_days == 60
    assert record.approved_by == APPROVER
    assert record.approved_at == NOW


def test_an_optional_value_that_was_not_approved_is_left_empty() -> None:
    values = {k: v for k, v in LEASE_VALUES.items() if k != "notice_period_days"}
    record = build(make_document("lease"), values)
    assert isinstance(record, Lease)
    assert record.notice_period_days is None
    assert record.property_id is None


def test_a_lease_that_ends_on_its_start_date_is_allowed() -> None:
    values = {**LEASE_VALUES, "start_date": "2026-01-01", "end_date": "2026-01-01"}
    assert isinstance(build(make_document("lease"), values), Lease)


def test_a_lease_that_ends_before_it_starts_is_refused() -> None:
    values = {**LEASE_VALUES, "start_date": "2026-12-18", "end_date": "2025-12-19"}
    with pytest.raises(RecordError, match="before"):
        build(make_document("lease"), values)


@pytest.mark.parametrize("missing", ["lease_reference", "start_date", "end_date", "rent_amount"])
def test_a_missing_required_lease_value_is_refused(missing: str) -> None:
    values = {k: v for k, v in LEASE_VALUES.items() if k != missing}
    with pytest.raises(RecordError, match="missing"):
        build(make_document("lease"), values)


def test_text_that_is_too_long_is_refused_with_its_limit() -> None:
    values = {**LEASE_VALUES, "lease_reference": "X" * 121}
    with pytest.raises(RecordError, match="too long"):
        build(make_document("lease"), values)


@pytest.mark.parametrize(
    "rent",
    ["INR 0.00", "INR 1000000000000.00", "42000.00", "INRR 5.00", "INR NaN", "INR abc"],
)
def test_a_rent_amount_outside_the_supported_range_is_refused(rent: str) -> None:
    with pytest.raises(RecordError):
        build(make_document("lease"), {**LEASE_VALUES, "rent_amount": rent})


def test_insurance_is_built_from_the_approved_values() -> None:
    record = build(make_document("insurance_policy"), INSURANCE_VALUES)

    assert isinstance(record, InsurancePolicy)
    assert record.policy_number == "POL-2027-0042"
    assert record.provider_name == "Example Mutual Insurance"
    assert record.coverage_start_date == date(2026, 7, 1)
    assert record.coverage_end_date == date(2027, 6, 30)
    assert record.coverage_summary == "Buildings and contents"


def test_insurance_summary_is_optional() -> None:
    values = {k: v for k, v in INSURANCE_VALUES.items() if k != "coverage_summary"}
    record = build(make_document("insurance_policy"), values)
    assert isinstance(record, InsurancePolicy)
    assert record.coverage_summary is None


def test_insurance_that_ends_before_it_starts_is_refused() -> None:
    values = {**INSURANCE_VALUES, "coverage_end_date": "2026-06-30"}
    with pytest.raises(RecordError, match="before"):
        build(make_document("insurance_policy"), values)


def test_a_compliance_certificate_is_built_from_the_approved_values() -> None:
    record = build(make_document("compliance_certificate"), COMPLIANCE_VALUES)

    assert isinstance(record, ComplianceRecord)
    assert record.record_type == "Fire safety certificate"
    assert record.reference_number == "FS-2026-0887"
    assert record.issued_at == date(2025, 12, 13)
    assert record.expires_at == date(2026, 12, 12)


def test_a_certificate_that_expires_before_it_was_issued_is_refused() -> None:
    values = {**COMPLIANCE_VALUES, "expires_at": "2025-01-01"}
    with pytest.raises(RecordError, match="before"):
        build(make_document("compliance_certificate"), values)


@pytest.mark.parametrize("document_type", ["inspection_report", "other", "unknown"])
def test_types_without_a_record_table_build_nothing(document_type: str) -> None:
    assert build(make_document(document_type), {}) is None


def test_only_approved_or_corrected_values_with_a_clean_value_are_used() -> None:
    fields = [
        field("a", "approved", "1"),
        field("b", "corrected", "2"),
        field("c", "pending", "3"),
        field("d", "rejected", "4"),
        field("e", "approved", None),  # approved but never normalised: unusable
    ]
    assert approved_values(fields) == {"a": "1", "b": "2"}