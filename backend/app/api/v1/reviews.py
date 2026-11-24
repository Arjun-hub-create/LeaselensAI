import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, CurrentAuth, DbSession, require_roles
from app.documents.fields import FieldSpec, fields_for
from app.documents.normalise import FieldKind, normalise_value
from app.documents.records import RecordError, approved_values, build_record
from app.models import Document, DocumentPage, ExtractedField, ExtractionRun
from app.schemas.document import DocumentOut
from app.schemas.extraction import (
    DocumentRejection,
    ExtractionOut,
    FieldDecision,
    FieldOut,
    PageOut,
    PagesOut,
    RunOut,
)

router = APIRouter(prefix="/documents", tags=["review"])

# Only these roles may decide. require_roles also enforces the CSRF header on unsafe methods.
ReviewAuth = Annotated[AuthContext, Depends(require_roles("admin", "reviewer"))]

AWAITING_REVIEW = "needs_review"
DECIDED = ("approved", "corrected")

BAD_VALUE_HELP: dict[FieldKind, str] = {
    "date": "Enter one clear date, for example 30 June 2027 or 2027-06-30.",
    "money": "Enter one amount with its currency, for example INR 42,000.",
    "integer": "Enter a whole number of days, for example 60.",
    "text": "Enter some text.",
}


def get_document(
    db: Session, ctx: AuthContext, document_id: uuid.UUID, lock: bool = False
) -> Document:
    """Load a document only if it belongs to the caller's workspace. Otherwise it is 'not found'."""
    query = select(Document).where(
        Document.id == document_id,
        Document.workspace_id == ctx.workspace.id,
    )
    if lock:
        query = query.with_for_update()
    document = db.execute(query).scalar_one_or_none()
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    return document


def latest_run(db: Session, document: Document) -> ExtractionRun | None:
    return db.execute(
        select(ExtractionRun)
        .where(
            ExtractionRun.document_id == document.id,
            ExtractionRun.workspace_id == document.workspace_id,
        )
        .order_by(ExtractionRun.started_at.desc(), ExtractionRun.id)
        .limit(1)
    ).scalar_one_or_none()


def spec_map(document: Document) -> dict[str, FieldSpec]:
    return {spec.key: spec for spec in fields_for(document.document_type)}


def to_field_out(field: ExtractedField, spec: FieldSpec | None) -> FieldOut:
    value = field.value_json or {}
    return FieldOut(
        id=field.id,
        field_key=field.field_key,
        label=spec.label if spec else field.field_key,
        kind=spec.kind if spec else "text",
        required=spec.required if spec else False,
        raw_value=value.get("raw"),
        corrected_value=value.get("corrected"),
        normalised_value=field.normalised_value,
        page_number=field.page_number,
        evidence_quote=field.evidence_quote,
        problems=list(field.problems or []),
        review_status=field.review_status,
        reviewed_by=field.reviewed_by,
        reviewed_at=field.reviewed_at,
        review_note=field.review_note,
    )


@router.get("/{document_id}/extractions", response_model=ExtractionOut)
def get_extraction(document_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> ExtractionOut:
    document = get_document(db, ctx, document_id)
    run = latest_run(db, document)
    specs = spec_map(document)

    fields: list[ExtractedField] = []
    if run is not None:
        fields = list(
            db.execute(
                select(ExtractedField).where(
                    ExtractedField.extraction_run_id == run.id,
                    ExtractedField.workspace_id == ctx.workspace.id,
                )
            ).scalars()
        )
    order = {key: index for index, key in enumerate(specs)}
    fields.sort(key=lambda f: (order.get(f.field_key, len(order)), f.field_key))

    return ExtractionOut(
        document_id=document.id,
        document_type=document.document_type,
        document_status=document.status,
        run=None
        if run is None
        else RunOut(
            id=run.id,
            status=run.status,
            model_name=run.model_name,
            prompt_version=run.prompt_version,
            notes=list(run.validation_errors or []),
            started_at=run.started_at,
            finished_at=run.finished_at,
        ),
        fields=[to_field_out(f, specs.get(f.field_key)) for f in fields],
    )


@router.get("/{document_id}/pages", response_model=PagesOut)
def get_pages(document_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> PagesOut:
    document = get_document(db, ctx, document_id)
    rows = db.execute(
        select(DocumentPage)
        .where(
            DocumentPage.document_id == document.id,
            DocumentPage.workspace_id == ctx.workspace.id,
        )
        .order_by(DocumentPage.page_number)
    ).scalars()
    return PagesOut(
        items=[
            PageOut(page_number=row.page_number, text=row.extracted_text, has_text=row.has_text)
            for row in rows
        ]
    )


@router.patch("/{document_id}/fields/{field_id}", response_model=FieldOut)
def decide_field(
    document_id: uuid.UUID,
    field_id: uuid.UUID,
    body: FieldDecision,
    ctx: ReviewAuth,
    db: DbSession,
) -> FieldOut:
    document = get_document(db, ctx, document_id, lock=True)
    if document.status != AWAITING_REVIEW:
        raise HTTPException(status.HTTP_409_CONFLICT, "This document is not awaiting review.")

    field = db.execute(
        select(ExtractedField)
        .where(
            ExtractedField.id == field_id,
            ExtractedField.document_id == document.id,
            ExtractedField.workspace_id == ctx.workspace.id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if field is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Field not found.")

    run = latest_run(db, document)
    if run is None or field.extraction_run_id != run.id:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This field belongs to an older extraction run."
        )

    spec = spec_map(document).get(field.field_key)
    kind: FieldKind = spec.kind if spec else "text"
    raw = (field.value_json or {}).get("raw")
    now = datetime.now(UTC)

    if body.action == "reset":
        if field.review_status == "pending":
            raise HTTPException(status.HTTP_409_CONFLICT, "This field has no decision to change.")
        field.review_status = "pending"
        field.reviewed_by = None
        field.reviewed_at = None
        field.review_note = None
        field.value_json = {"raw": raw}  # drops any correction
        field.normalised_value = normalise_value(kind, raw) if raw is not None else None
    else:
        if field.review_status != "pending":
            raise HTTPException(
                status.HTTP_409_CONFLICT, "This field already has a decision. Change it first."
            )
        if body.action == "approve":
            if raw is None:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "There is no value to approve. Use Edit to enter it.",
                )
            if field.normalised_value is None:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "The value could not be read in a clear format. Use Edit to enter it.",
                )
            field.review_status = "approved"
        elif body.action == "correct":
            normalised = normalise_value(kind, body.value)
            if normalised is None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, BAD_VALUE_HELP[kind])
            field.value_json = {"raw": raw, "corrected": body.value}
            field.normalised_value = normalised
            field.review_status = "corrected"
        else:  # reject
            field.review_status = "rejected"
            field.review_note = body.reason
        field.reviewed_by = ctx.user.id
        field.reviewed_at = now

    db.commit()
    db.refresh(field)
    return to_field_out(field, spec)


@router.post("/{document_id}/approve", response_model=DocumentOut)
def approve_document(document_id: uuid.UUID, ctx: ReviewAuth, db: DbSession) -> DocumentOut:
    document = get_document(db, ctx, document_id, lock=True)
    if document.status != AWAITING_REVIEW:
        raise HTTPException(status.HTTP_409_CONFLICT, "This document is not awaiting review.")

    run = latest_run(db, document)
    by_key: dict[str, ExtractedField] = {}
    if run is not None:
        by_key = {
            f.field_key: f
            for f in db.execute(
                select(ExtractedField).where(ExtractedField.extraction_run_id == run.id)
            ).scalars()
        }

    unresolved: list[str] = []
    for spec in fields_for(document.document_type):
        if not spec.required:
            continue
        field = by_key.get(spec.key)
        if field is None or field.review_status not in DECIDED or field.normalised_value is None:
            unresolved.append(spec.label)
    if unresolved:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"These required fields still need an approved or corrected value: {', '.join(unresolved)}.",
        )

    approved_at = datetime.now(UTC)
    try:
        record = build_record(
            document, approved_values(by_key.values()), ctx.user.id, approved_at
        )
    except RecordError as error:
        # Nothing has been changed yet, so there is nothing to undo.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None

    # The record and the document's new status are saved together, or not at all.
    if record is not None:
        db.add(record)
    document.status = "approved"
    document.reviewed_by = ctx.user.id
    document.reviewed_at = approved_at
    document.review_note = None
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The approved record could not be saved. Nothing was changed.",
        ) from None
    db.refresh(document)
    return DocumentOut.model_validate(document)


@router.post("/{document_id}/reject", response_model=DocumentOut)
def reject_document(
    document_id: uuid.UUID, body: DocumentRejection, ctx: ReviewAuth, db: DbSession
) -> DocumentOut:
    document = get_document(db, ctx, document_id, lock=True)
    if document.status not in (AWAITING_REVIEW, "ocr_required"):
        raise HTTPException(status.HTTP_409_CONFLICT, "This document cannot be rejected now.")

    document.status = "rejected"  # a rejected file may be uploaded again
    document.reviewed_by = ctx.user.id
    document.reviewed_at = datetime.now(UTC)
    document.review_note = body.reason
    db.commit()
    db.refresh(document)
    return DocumentOut.model_validate(document)