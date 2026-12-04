"""Upcoming expiry review: which approved records end soon, grouped by property.

Plain code. It only reads, and it never asks a model anything. Records that have already ended are
left out on purpose: a policy replaced by a newer one would otherwise look "expired" forever.
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from pydantic import Field
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models import ComplianceRecord, InsurancePolicy, Lease, Property
from app.workflows.engine import (
    Step,
    StepContext,
    StepError,
    StepOutput,
    WorkflowDefinition,
    WorkflowParams,
)

MAX_PER_KIND = 500
NO_PROPERTY_LABEL = "No property assigned"


class ExpiryReviewParams(WorkflowParams):
    within_days: int = Field(default=60, ge=1, le=365)


@dataclass(frozen=True)
class ExpiringItem:
    kind: str
    record_id: UUID
    document_id: UUID
    property_id: UUID | None
    property_name: str | None
    title: str
    reference: str
    expires_on: date
    days_remaining: int


# kind, model, the expiry column, and how to read (title, reference, expiry date) from a record
SPECS: tuple[tuple[str, Any, Any, Callable[[Any], tuple[str, str, date]]], ...] = (
    ("lease", Lease, Lease.end_date, lambda r: ("Lease", r.lease_reference, r.end_date)),
    (
        "insurance_policy",
        InsurancePolicy,
        InsurancePolicy.coverage_end_date,
        lambda r: ("Insurance policy", r.policy_number, r.coverage_end_date),
    ),
    (
        "compliance_certificate",
        ComplianceRecord,
        ComplianceRecord.expires_at,
        lambda r: (r.record_type, r.reference_number, r.expires_at),
    ),
)


def find_expiring(
    db: Session, workspace_id: UUID, start: date, end: date, property_id: UUID | None
) -> tuple[list[ExpiringItem], bool]:
    """Approved records ending from start to end (both included), and whether a kind hit the cap."""
    items: list[ExpiringItem] = []
    truncated = False
    for kind, model, expiry_column, read in SPECS:
        conditions = [
            model.workspace_id == workspace_id,
            expiry_column >= start,
            expiry_column <= end,
        ]
        if property_id is not None:
            conditions.append(model.property_id == property_id)
        rows = db.execute(
            select(model, Property.name)
            .outerjoin(
                Property,
                and_(Property.id == model.property_id, Property.workspace_id == model.workspace_id),
            )
            .where(*conditions)
            .order_by(expiry_column, model.id)
            .limit(MAX_PER_KIND + 1)
        ).all()
        if len(rows) > MAX_PER_KIND:
            truncated = True
            rows = rows[:MAX_PER_KIND]
        for record, property_name in rows:
            title, reference, expires_on = read(record)
            items.append(
                ExpiringItem(
                    kind=kind,
                    record_id=record.id,
                    document_id=record.source_document_id,
                    property_id=record.property_id,
                    property_name=property_name,
                    title=title,
                    reference=reference,
                    expires_on=expires_on,
                    days_remaining=(expires_on - start).days,
                )
            )
    return items, truncated


def _params(ctx: StepContext) -> ExpiryReviewParams:
    if not isinstance(ctx.params, ExpiryReviewParams):
        raise StepError("BAD_PARAMS")
    return ctx.params


def _sort_key(item: ExpiringItem) -> tuple[date, str, str]:
    return (item.expires_on, item.kind, str(item.record_id))


def _find(ctx: StepContext) -> StepOutput:
    params = _params(ctx)
    start = ctx.today
    end = start + timedelta(days=params.within_days)
    items, truncated = find_expiring(ctx.db, ctx.workspace_id, start, end, params.property_id)
    ctx.state["items"] = items
    ctx.state["truncated"] = truncated
    counts = Counter(item.kind for item in items)
    return StepOutput(
        input_summary={
            "from": start.isoformat(),
            "to": end.isoformat(),
            "property_id": str(params.property_id) if params.property_id else None,
        },
        output_summary={
            "found": len(items),
            "leases": counts["lease"],
            "insurance_policies": counts["insurance_policy"],
            "compliance_certificates": counts["compliance_certificate"],
            "truncated": truncated,
        },
    )


def _group(ctx: StepContext) -> StepOutput:
    items: list[ExpiringItem] = ctx.state["items"]
    grouped: dict[UUID | None, list[ExpiringItem]] = {}
    for item in sorted(items, key=_sort_key):
        grouped.setdefault(item.property_id, []).append(item)
    groups = sorted(
        grouped.values(),
        key=lambda group: (group[0].expires_on, group[0].property_name or "", str(group[0].property_id)),
    )
    ctx.state["groups"] = groups
    return StepOutput(
        input_summary={"records": len(items)},
        output_summary={
            "properties": sum(1 for group in groups if group[0].property_id is not None),
            "records_without_property": sum(
                len(group) for group in groups if group[0].property_id is None
            ),
        },
    )


def _prepare(ctx: StepContext) -> StepOutput:
    params = _params(ctx)
    items: list[ExpiringItem] = ctx.state["items"]
    groups: list[list[ExpiringItem]] = ctx.state["groups"]
    counts = Counter(item.kind for item in items)
    ctx.state["result"] = {
        "as_of": ctx.today.isoformat(),
        "within_days": params.within_days,
        "total": len(items),
        "by_kind": {kind: counts[kind] for kind, *_ in SPECS},
        "truncated": ctx.state["truncated"],
        "properties": [
            {
                "property_id": str(group[0].property_id) if group[0].property_id else None,
                "property_name": group[0].property_name,
                "count": len(group),
                "soonest_expires_on": group[0].expires_on.isoformat(),
                "items": [
                    {
                        "kind": item.kind,
                        "record_id": str(item.record_id),
                        "document_id": str(item.document_id),
                        "title": item.title,
                        "reference": item.reference,
                        "expires_on": item.expires_on.isoformat(),
                        "days_remaining": item.days_remaining,
                    }
                    for item in group
                ],
            }
            for group in groups
        ],
    }
    return StepOutput(input_summary={"groups": len(groups)}, output_summary={"records": len(items)})


EXPIRY_REVIEW = WorkflowDefinition(
    code="expiry_review",
    name="Upcoming expiry review",
    version=1,
    description=(
        "Finds approved leases, insurance policies and compliance certificates that end soon, "
        "grouped by property. It only reads records and changes nothing."
    ),
    enabled=True,
    params_model=ExpiryReviewParams,
    steps=(
        Step("find", "Find expiring records", _find),
        Step("group", "Group by property", _group),
        Step("prepare", "Prepare the review list", _prepare),
    ),
)