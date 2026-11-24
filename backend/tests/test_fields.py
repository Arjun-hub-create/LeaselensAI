from app.documents.fields import FIELD_SPECS, fields_for

VALID_KINDS = {"text", "date", "money", "integer"}


def keys(document_type: str) -> list[str]:
    return [spec.key for spec in fields_for(document_type)]


def test_each_document_type_has_the_agreed_fields() -> None:
    assert keys("lease") == [
        "lease_reference", "start_date", "end_date", "rent_amount", "notice_period_days",
    ]
    assert keys("insurance_policy") == [
        "policy_number", "provider_name", "coverage_start_date", "coverage_end_date", "coverage_summary",
    ]
    assert keys("compliance_certificate") == [
        "record_type", "reference_number", "issued_at", "expires_at",
    ]


def test_other_types_have_no_fields_to_extract() -> None:
    for document_type in ("inspection_report", "other", "unknown", "nonsense"):
        assert fields_for(document_type) == ()


def test_the_specs_are_well_formed() -> None:
    for document_type, specs in FIELD_SPECS.items():
        assert len({spec.key for spec in specs}) == len(specs), f"duplicate key in {document_type}"
        assert any(spec.required for spec in specs)
        for spec in specs:
            assert spec.kind in VALID_KINDS
            assert spec.label
            assert spec.description