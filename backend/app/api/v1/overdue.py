import uuid
from datetime import date

from fastapi import APIRouter

from app.api.deps import CurrentAuth, DbSession
from app.api.v1.properties import get_owned_property
from app.ledger.overdue import OVERDUE_RULE
from app.ledger.queries import property_overdue
from app.schemas.overdue import CurrencyOverdueOut, OverdueChargeOut, OverdueList

router = APIRouter(prefix="/properties/{property_id}/ledger/overdue", tags=["ledger"])


def today() -> date:
    """The server's local date. Tests replace this so results do not depend on the real date."""
    return date.today()


@router.get("", response_model=OverdueList)
def get_overdue(property_id: uuid.UUID, ctx: CurrentAuth, db: DbSession) -> OverdueList:
    prop = get_owned_property(db, ctx, property_id)
    now = today()
    results = property_overdue(db, ctx.workspace.id, prop.id, now)
    return OverdueList(
        property_id=prop.id,
        as_of=now,
        rule=OVERDUE_RULE,
        currencies=[
            CurrencyOverdueOut(
                currency_code=item.currency_code,
                overdue_amount=item.overdue_amount,
                not_yet_due_amount=item.not_yet_due_amount,
                max_days_overdue=item.max_days_overdue,
                oldest_due_date=item.oldest_due_date,
                overdue_charges=[
                    OverdueChargeOut(
                        charge_id=charge.charge_id,
                        due_date=charge.due_date,
                        original_amount=charge.original_amount,
                        unsettled_amount=charge.unsettled_amount,
                        days_overdue=charge.days_overdue,
                    )
                    for charge in item.overdue_charges
                ],
            )
            for item in results
        ],
    )