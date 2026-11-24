"""Save the result of an extraction: one run, plus its fields as proposals for a person to review."""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.documents.extractor import ExtractionOutcome
from app.models import Document, ExtractedField, ExtractionRun

# Notes that mean the machine could not do its job properly, so a person needs to look harder.
ATTENTION_NOTES = frozenset(
    {
        "MODEL_OUTPUT_INVALID",
        "CLASSIFICATION_FAILED",
        "CONTEXT_LIMIT_HIT",
        "TEXT_TRUNCATED",
        "NO_TEXT",
    }
)


def save_extraction(
    db: Session,
    document: Document,
    outcome: ExtractionOutcome,
    *,
    model_name: str,
    prompt_version: str,
    started_at: datetime,
) -> ExtractionRun:
    """Add the run and its fields to the session. The caller commits."""
    needs_attention = any(note in ATTENTION_NOTES for note in outcome.notes)
    run = ExtractionRun(
        workspace_id=document.workspace_id,
        document_id=document.id,
        model_name=model_name,
        prompt_version=prompt_version,
        status="needs_review" if needs_attention else "succeeded",
        raw_output=None,  # raw model text can contain document content, so it is not kept
        validation_errors=list(outcome.notes) or None,
        started_at=started_at,
        finished_at=datetime.now(UTC),
    )
    db.add(run)
    db.flush()  # the run must exist before the fields that point at it

    db.add_all(
        ExtractedField(
            workspace_id=document.workspace_id,
            document_id=document.id,
            extraction_run_id=run.id,
            field_key=field.key,
            value_json={"raw": field.raw_value},
            normalised_value=field.normalised_value,
            page_number=field.page_number,
            evidence_quote=field.quote,
            problems=list(field.problems),
            review_status="pending",
        )
        for field in outcome.fields
    )
    document.document_type = outcome.document_type
    document.status = "needs_review"  # every document goes to a person, whatever the machine found
    return run