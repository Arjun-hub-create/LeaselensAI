"""The fields we extract for each document type. They match the Review screen and docs/05."""

from dataclasses import dataclass

from app.documents.normalise import FieldKind


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    kind: FieldKind
    required: bool
    description: str  # used in the prompt, so it names how the value appears in a document


FIELD_SPECS: dict[str, tuple[FieldSpec, ...]] = {
    "lease": (
        FieldSpec("lease_reference", "Lease reference", "text", True, "the reference or number that identifies the lease"),
        FieldSpec("start_date", "Lease start date", "date", True, "the date the lease term starts"),
        FieldSpec("end_date", "Lease end date", "date", True, "the date the lease term ends"),
        FieldSpec("rent_amount", "Monthly rent", "money", True, "the rent amount, with its currency"),
        FieldSpec("notice_period_days", "Notice period (days)", "integer", False, "the notice period, as a number of days"),
    ),
    "insurance_policy": (
        FieldSpec("policy_number", "Policy number", "text", True, "the insurance policy number"),
        FieldSpec("provider_name", "Insurer", "text", True, "the name of the insurance company only"),
        FieldSpec("coverage_start_date", "Coverage start date", "date", True, "the date cover starts"),
        FieldSpec("coverage_end_date", "Coverage end date", "date", True, "the policy expiry date"),
        FieldSpec("coverage_summary", "Coverage summary", "text", False, "a short description of what is covered"),
    ),
    "compliance_certificate": (
        FieldSpec("record_type", "Record type", "text", True, "what kind of certificate this is"),
        FieldSpec("reference_number", "Reference number", "text", True, "the certificate reference number"),
        FieldSpec("issued_at", "Issue date", "date", True, "the date the certificate was issued"),
        FieldSpec("expires_at", "Expiry date", "date", True, "the date the certificate stops being valid"),
    ),
}


def fields_for(document_type: str) -> tuple[FieldSpec, ...]:
    """The fields to extract. Other document types have none: we classify them but extract nothing."""
    return FIELD_SPECS.get(document_type, ())