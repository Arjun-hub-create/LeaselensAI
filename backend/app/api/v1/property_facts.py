import uuid
from collections.abc import Sequence
from datetime import date
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import AuthContext, CurrentAuth, DbSession
from app.api.v1.properties import get_owned_property
from app.models import ComplianceRecord, InsurancePolicy, Lease, User
from app.schemas.property_facts import (
    ComplianceFact,
    InsuranceFact,
    LeaseFact,
    PropertyFacts,
)

router = APIRouter(prefix="/properties/{property_id}/facts", tags=["property-facts"])

MAX_PER_KIND = 100


def today() -> date:
    """The server's local date. Tests replace this so results do not depend on the real date."""
    return date.today()


def _rows(
    db: DbSession, ctx: AuthContext, property_id: uuid.UUID, model: Any, order_column: Any
) -> Sequence[Any]:
    """Approved records of one kind for one property, latest end date first, with the approver's name."""
    return db.execute(
        select(model, User.display_name)
        .outerjoin(User, User.id == model.approved_by)
        .where(model.workspace_id == ctx.workspace.id, model.property_id == property_id)
        .order_by(order_column.desc(), model.id)
        .limit(MAX_PER_KIND)
    ).all()


@router.get("", response_model=PropertyFacts)
def get_facts(property_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> PropertyFacts:
    """Facts a person has approved. Unreviewed AI suggestions are never included."""
    prop = get_owned_property(db, ctx, property_id)
    now = today()

    return PropertyFacts(
        as_of=now,
        leases=[
            LeaseFact(
                id=lease.id,
                source_document_id=lease.source_document_id,
                lease_reference=lease.lease_reference,
                start_date=lease.start_date,
                end_date=lease.end_date,
                notice_period_days=lease.notice_period_days,
                rent_amount=lease.rent_amount,
                currency_code=lease.currency_code,
                days_remaining=(lease.end_date - now).days,
                approved_at=lease.approved_at,
                approved_by_name=name,
            )
            for lease, name in _rows(db, ctx, prop.id, Lease, Lease.end_date)
        ],
        insurance_policies=[
            InsuranceFact(
                id=policy.id,
                source_document_id=policy.source_document_id,
                policy_number=policy.policy_number,
                provider_name=policy.provider_name,
                coverage_start_date=policy.coverage_start_date,
                coverage_end_date=policy.coverage_end_date,
                coverage_summary=policy.coverage_summary,
                days_remaining=(policy.coverage_end_date - now).days,
                approved_at=policy.approved_at,
                approved_by_name=name,
            )
            for policy, name in _rows(
                db, ctx, prop.id, InsurancePolicy, InsurancePolicy.coverage_end_date
            )
        ],
        compliance_records=[
            ComplianceFact(
                id=record.id,
                source_document_id=record.source_document_id,
                record_type=record.record_type,
                reference_number=record.reference_number,
                issued_at=record.issued_at,
                expires_at=record.expires_at,
                days_remaining=(record.expires_at - now).days,
                approved_at=record.approved_at,
                approved_by_name=name,
            )
            for record, name in _rows(db, ctx, prop.id, ComplianceRecord, ComplianceRecord.expires_at)
        ],
    )