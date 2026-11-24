from collections.abc import Sequence
from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Query
from sqlalchemy import and_, select

from app.api.deps import AuthContext, CurrentAuth, DbSession
from app.models import ComplianceRecord, InsurancePolicy, Lease, Property
from app.schemas.expiry import ExpiryItem, ExpiryList

router = APIRouter(prefix="/expiries", tags=["expiries"])

MAX_PER_KIND = 500


def today() -> date:
    """The server's local date. Tests replace this so results do not depend on the real date."""
    return date.today()


def _fetch(
    db: DbSession, ctx: AuthContext, model: Any, expiry_column: Any, start: date, end: date
) -> Sequence[Any]:
    """Records of one kind in the caller's workspace that expire from start to end, soonest first."""
    return db.execute(
        select(model, Property.name)
        .outerjoin(
            Property,
            and_(Property.id == model.property_id, Property.workspace_id == model.workspace_id),
        )
        .where(
            model.workspace_id == ctx.workspace.id,
            expiry_column >= start,
            expiry_column <= end,
        )
        .order_by(expiry_column, model.id)
        .limit(MAX_PER_KIND)
    ).all()


@router.get("", response_model=ExpiryList)
def list_expiries(
    ctx: CurrentAuth,
    db: DbSession,
    within_days: Annotated[int, Query(ge=1, le=365)] = 60,
) -> ExpiryList:
    """Approved records ending soon. Records that already ended are deliberately not listed:
    a policy replaced by a newer one would otherwise look "expired" forever."""
    start = today()
    end = start + timedelta(days=within_days)
    items: list[ExpiryItem] = []

    for lease, property_name in _fetch(db, ctx, Lease, Lease.end_date, start, end):
        items.append(
            ExpiryItem(
                kind="lease",
                record_id=lease.id,
                document_id=lease.source_document_id,
                property_id=lease.property_id,
                property_name=property_name,
                title="Lease",
                reference=lease.lease_reference,
                expires_on=lease.end_date,
                days_remaining=(lease.end_date - start).days,
            )
        )
    for policy, property_name in _fetch(
        db, ctx, InsurancePolicy, InsurancePolicy.coverage_end_date, start, end
    ):
        items.append(
            ExpiryItem(
                kind="insurance_policy",
                record_id=policy.id,
                document_id=policy.source_document_id,
                property_id=policy.property_id,
                property_name=property_name,
                title="Insurance policy",
                reference=policy.policy_number,
                expires_on=policy.coverage_end_date,
                days_remaining=(policy.coverage_end_date - start).days,
            )
        )
    for record, property_name in _fetch(
        db, ctx, ComplianceRecord, ComplianceRecord.expires_at, start, end
    ):
        items.append(
            ExpiryItem(
                kind="compliance_certificate",
                record_id=record.id,
                document_id=record.source_document_id,
                property_id=record.property_id,
                property_name=property_name,
                title=record.record_type,
                reference=record.reference_number,
                expires_on=record.expires_at,
                days_remaining=(record.expires_at - start).days,
            )
        )

    items.sort(key=lambda item: (item.expires_on, item.kind, str(item.record_id)))
    return ExpiryList(as_of=start, within_days=within_days, items=items)