import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select

from app.api.deps import AuthContext, CurrentAuth, DbSession, require_roles
from app.api.v1.properties import get_owned_property
from app.ledger.queries import property_balances
from app.models import PropertyLedgerEntry as Entry
from app.schemas.ledger import (
    BalanceList,
    BalanceOut,
    EntryType,
    LedgerEntryCreate,
    LedgerEntryOut,
    LedgerPage,
)

router = APIRouter(prefix="/properties/{property_id}/ledger", tags=["ledger"])

# Every role may read. Only these roles may add an entry. require_roles also checks the CSRF header.
WriteAuth = Annotated[AuthContext, Depends(require_roles("admin", "property_manager"))]


@router.get("", response_model=LedgerPage)
def list_entries(
    property_id: uuid.UUID,
    ctx: CurrentAuth,
    db: DbSession,
    entry_type: Annotated[EntryType | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> LedgerPage:
    prop = get_owned_property(db, ctx, property_id)
    conditions = [Entry.workspace_id == ctx.workspace.id, Entry.property_id == prop.id]
    if entry_type is not None:
        conditions.append(Entry.entry_type == entry_type)

    total = db.execute(select(func.count()).select_from(Entry).where(*conditions)).scalar_one()
    rows = (
        db.execute(
            select(Entry)
            .where(*conditions)
            .order_by(Entry.posted_at.desc(), Entry.id)
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return LedgerPage(
        items=[LedgerEntryOut.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/balance", response_model=BalanceList)
def get_balance(property_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> BalanceList:
    prop = get_owned_property(db, ctx, property_id)
    balances = property_balances(db, ctx.workspace.id, prop.id)
    return BalanceList(
        property_id=prop.id,
        balances=[
            BalanceOut(
                currency_code=item.currency_code,
                charges=item.charges,
                payments=item.payments,
                adjustments_increase=item.adjustments_increase,
                adjustments_decrease=item.adjustments_decrease,
                balance_owed=item.balance_owed,
            )
            for item in balances
        ],
    )


@router.post("", response_model=LedgerEntryOut, status_code=status.HTTP_201_CREATED)
def add_entry(
    property_id: uuid.UUID, body: LedgerEntryCreate, ctx: WriteAuth, db: DbSession
) -> LedgerEntryOut:
    prop = get_owned_property(db, ctx, property_id)
    entry = Entry(workspace_id=ctx.workspace.id, property_id=prop.id, **body.model_dump())
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return LedgerEntryOut.model_validate(entry)