"""Overdue payment reminder drafts.

For every ACTIVE property with overdue charges (by the project's overdue rule), this prepares a draft
message and saves it as a PENDING approval request. Plain code writes the text from a template:
no model is involved, so the draft is exact and testable. NOTHING IS SENT: there is no sending
feature, and approving a draft only records the decision.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.ledger.overdue import CurrencyOverdue
from app.ledger.queries import property_overdue
from app.models import ApprovalRequest, Lease, Property, Workspace
from app.workflows.engine import (
    Step,
    StepContext,
    StepOutput,
    WorkflowDefinition,
    WorkflowParams,
)

ACTION_TYPE = "reminder_draft"
TARGET_TYPE = "property"
MAX_PROPERTIES = 500
MAX_LISTED_CHARGES = 10  # per currency, so a draft never grows without limit


class ReminderCharge(BaseModel):
    ledger_entry_id: UUID
    due_date: date
    unsettled_amount: Decimal  # saved as a string such as "100.00"
    days_overdue: int


class ReminderCurrency(BaseModel):
    currency_code: str
    overdue_amount: Decimal
    oldest_due_date: date
    max_days_overdue: int
    charges: list[ReminderCharge]


class ReminderDraftPayload(BaseModel):
    """The fixed shape of a reminder draft. It is checked again when a person decides on it."""

    model_config = ConfigDict(extra="forbid")

    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    property_id: UUID
    property_name: str
    as_of: date
    overdue: list[ReminderCurrency] = Field(min_length=1, max_length=10)
    source_ledger_entry_ids: list[UUID]
    source_document_ids: list[UUID]
    generated_by: Literal["agent", "workflow"]
    model: str | None = None
    prompt_version: str | None = None


class ReminderDraftParams(WorkflowParams):
    """Only an optional property to limit the run to."""


def long_date(value: date) -> str:
    return f"{value.day} {value:%B %Y}"


def money(currency: str, amount: Decimal) -> str:
    return f"{currency} {amount:,.2f}"


def _days(count: int) -> str:
    return f"{count} day" if count == 1 else f"{count} days"


def build_reminder_payload(
    *,
    property_id: UUID,
    property_name: str,
    workspace_name: str,
    lease_reference: str | None,
    lease_document_id: UUID | None,
    overdue: Sequence[CurrencyOverdue],
    as_of: date,
) -> ReminderDraftPayload:
    """The draft for one property. Raises ValueError if nothing is overdue."""
    currencies = [item for item in overdue if item.overdue_charges]
    if not currencies:
        raise ValueError("Nothing is overdue, so there is nothing to remind about.")

    lines: list[str] = []
    totals: list[str] = []
    for item in currencies:
        listed = item.overdue_charges[:MAX_LISTED_CHARGES]
        for charge in listed:
            lines.append(
                f"- {money(item.currency_code, charge.unsettled_amount)} was due on "
                f"{long_date(charge.due_date)} ({_days(charge.days_overdue)} overdue)"
            )
        if len(item.overdue_charges) > len(listed):
            lines.append(f"- and {len(item.overdue_charges) - len(listed)} more overdue charges")
        totals.append(f"Total overdue: {money(item.currency_code, item.overdue_amount)}")

    lease_part = f" (lease {lease_reference})" if lease_reference else ""
    body = (
        "Dear tenant,\n\n"
        f"This is a friendly reminder about {property_name}{lease_part}. According to our records, "
        f"the following amounts were unpaid after their due dates, as of {long_date(as_of)}:\n\n"
        + "\n".join(lines)
        + "\n\n"
        + "\n".join(totals)
        + "\n\n"
        "If you have already paid, please ignore this message and send us the payment details so we "
        "can update our records. If you have any questions, please get in touch.\n\n"
        f"Kind regards,\n{workspace_name}"
    )

    return ReminderDraftPayload(
        subject=f"Payment reminder: {property_name}",
        body=body,
        property_id=property_id,
        property_name=property_name,
        as_of=as_of,
        overdue=[
            ReminderCurrency(
                currency_code=item.currency_code,
                overdue_amount=item.overdue_amount,
                oldest_due_date=item.overdue_charges[0].due_date,
                max_days_overdue=item.max_days_overdue,
                charges=[
                    ReminderCharge(
                        ledger_entry_id=charge.charge_id,
                        due_date=charge.due_date,
                        unsettled_amount=charge.unsettled_amount,
                        days_overdue=charge.days_overdue,
                    )
                    for charge in item.overdue_charges
                ],
            )
            for item in currencies
        ],
        source_ledger_entry_ids=[
            charge.charge_id for item in currencies for charge in item.overdue_charges
        ],
        source_document_ids=[lease_document_id] if lease_document_id else [],
        generated_by="workflow",
    )


@dataclass(frozen=True)
class Candidate:
    property_id: UUID
    property_name: str
    overdue: tuple[CurrencyOverdue, ...]


def _find_overdue(ctx: StepContext) -> StepOutput:
    conditions = [Property.workspace_id == ctx.workspace_id, Property.status == "active"]
    if ctx.params.property_id is not None:
        conditions.append(Property.id == ctx.params.property_id)
    rows = (
        ctx.db.execute(
            select(Property.id, Property.name)
            .where(*conditions)
            .order_by(Property.property_code, Property.id)
            .limit(MAX_PROPERTIES + 1)
        )
        .all()
    )
    truncated = len(rows) > MAX_PROPERTIES
    rows = rows[:MAX_PROPERTIES]

    candidates: list[Candidate] = []
    for property_id, property_name in rows:
        overdue = tuple(
            item
            for item in property_overdue(ctx.db, ctx.workspace_id, property_id, ctx.today)
            if item.overdue_charges
        )
        if overdue:
            candidates.append(Candidate(property_id, property_name, overdue))

    ctx.state["candidates"] = candidates
    ctx.state["checked"] = len(rows)
    ctx.state["truncated"] = truncated
    return StepOutput(
        input_summary={
            "as_of": ctx.today.isoformat(),
            "property_id": str(ctx.params.property_id) if ctx.params.property_id else None,
        },
        output_summary={
            "properties_checked": len(rows),
            "properties_overdue": len(candidates),
            "truncated": truncated,
        },
    )


def _build_drafts(ctx: StepContext) -> StepOutput:
    candidates: list[Candidate] = ctx.state["candidates"]
    workspace = ctx.db.get(Workspace, ctx.workspace_id)
    workspace_name = workspace.name if workspace is not None else "Your property manager"

    drafts: list[tuple[Candidate, ReminderDraftPayload]] = []
    for candidate in candidates:
        lease = ctx.db.execute(
            select(Lease.lease_reference, Lease.source_document_id)
            .where(Lease.workspace_id == ctx.workspace_id, Lease.property_id == candidate.property_id)
            .order_by(Lease.end_date.desc(), Lease.id)
            .limit(1)
        ).first()
        payload = build_reminder_payload(
            property_id=candidate.property_id,
            property_name=candidate.property_name,
            workspace_name=workspace_name,
            lease_reference=lease.lease_reference if lease else None,
            lease_document_id=lease.source_document_id if lease else None,
            overdue=candidate.overdue,
            as_of=ctx.today,
        )
        drafts.append((candidate, payload))

    ctx.state["drafts"] = drafts
    return StepOutput(
        input_summary={"properties": len(candidates)},
        output_summary={"drafts_built": len(drafts)},
    )


def _save_drafts(ctx: StepContext) -> StepOutput:
    drafts: list[tuple[Candidate, ReminderDraftPayload]] = ctx.state["drafts"]
    ids = [candidate.property_id for candidate, _ in drafts]
    already_pending: set[UUID] = set()
    if ids:
        already_pending = set(
            ctx.db.execute(
                select(ApprovalRequest.target_id).where(
                    ApprovalRequest.workspace_id == ctx.workspace_id,
                    ApprovalRequest.action_type == ACTION_TYPE,
                    ApprovalRequest.status == "pending",
                    ApprovalRequest.target_id.in_(ids),
                )
            ).scalars()
        )

    requests: list[tuple[ApprovalRequest, Candidate]] = []
    skipped: list[Candidate] = []
    for candidate, payload in drafts:
        if candidate.property_id in already_pending:
            skipped.append(candidate)
            continue
        request = ApprovalRequest(
            workspace_id=ctx.workspace_id,
            requested_by=ctx.user_id,
            target_type=TARGET_TYPE,
            target_id=candidate.property_id,
            action_type=ACTION_TYPE,
            proposed_payload_json=payload.model_dump(mode="json"),
            status="pending",
            workflow_run_id=ctx.run_id,
        )
        ctx.db.add(request)
        requests.append((request, candidate))
    ctx.db.flush()  # gives every new request its id

    ctx.state["created"] = [
        {
            "approval_id": str(request.id),
            "property_id": str(candidate.property_id),
            "property_name": candidate.property_name,
            "currencies": [
                {"currency_code": item.currency_code, "overdue_amount": str(item.overdue_amount)}
                for item in candidate.overdue
            ],
        }
        for request, candidate in requests
    ]
    ctx.state["skipped"] = [
        {
            "property_id": str(candidate.property_id),
            "property_name": candidate.property_name,
            "reason": "ALREADY_PENDING",
        }
        for candidate in skipped
    ]
    return StepOutput(
        input_summary={"drafts": len(drafts)},
        output_summary={"created": len(requests), "already_pending": len(skipped)},
    )


def _prepare(ctx: StepContext) -> StepOutput:
    created: list[dict[str, object]] = ctx.state["created"]
    skipped: list[dict[str, str]] = ctx.state["skipped"]
    ctx.state["result"] = {
        "as_of": ctx.today.isoformat(),
        "properties_checked": ctx.state["checked"],
        "properties_overdue": len(created) + len(skipped),
        "drafts_created": len(created),
        "already_pending": len(skipped),
        "truncated": ctx.state["truncated"],
        "drafts": created,
        "skipped": skipped,
    }
    return StepOutput(input_summary={}, output_summary={"drafts_created": len(created)})


REMINDER_DRAFT = WorkflowDefinition(
    code="reminder_draft",
    name="Overdue payment reminder drafts",
    version=1,
    description=(
        "Finds active properties with overdue ledger charges and prepares a reminder draft for each, "
        "waiting for a person's approval. Nothing is ever sent. It cannot be started from this screen "
        "yet: until the Approvals screen exists it is run from the terminal."
    ),
    enabled=False,
    params_model=ReminderDraftParams,
    steps=(
        Step("find_overdue", "Find properties with overdue charges", _find_overdue),
        Step("build_drafts", "Write the drafts", _build_drafts),
        Step("save_drafts", "Save drafts for approval", _save_drafts),
        Step("prepare", "Prepare the summary", _prepare),
    ),
)