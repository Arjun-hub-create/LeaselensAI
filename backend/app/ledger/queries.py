from datetime import date
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ledger.balance import CurrencyBalance, balances_from_totals
from app.ledger.overdue import CurrencyOverdue, LedgerLine, compute_overdue
from app.models import PropertyLedgerEntry as Entry


def property_balances(db: Session, workspace_id: UUID, property_id: UUID) -> list[CurrencyBalance]:
    """The balance of one property in each currency. The database adds up; code does the arithmetic."""
    rows = db.execute(
        select(Entry.currency_code, Entry.entry_type, Entry.direction, func.sum(Entry.amount))
        .where(Entry.workspace_id == workspace_id, Entry.property_id == property_id)
        .group_by(Entry.currency_code, Entry.entry_type, Entry.direction)
    ).all()
    return balances_from_totals((row[0], row[1], row[2], row[3]) for row in rows)


def property_overdue(
    db: Session, workspace_id: UUID, property_id: UUID, today: date
) -> list[CurrencyOverdue]:
    """What is overdue on one property today. The whole ledger of that property is read."""
    rows = db.execute(
        select(
            Entry.id,
            Entry.entry_type,
            Entry.direction,
            Entry.amount,
            Entry.currency_code,
            Entry.due_date,
            Entry.posted_at,
        ).where(Entry.workspace_id == workspace_id, Entry.property_id == property_id)
    ).all()
    return compute_overdue(
        (
            LedgerLine(
                id=row.id,
                entry_type=row.entry_type,
                direction=row.direction,
                amount=row.amount,
                currency_code=row.currency_code,
                due_date=row.due_date,
                posted_at=row.posted_at,
            )
            for row in rows
        ),
        today,
    )