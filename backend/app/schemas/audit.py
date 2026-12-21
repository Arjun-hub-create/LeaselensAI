import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class AuditEventOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    actor_name: str | None
    actor_role: str | None
    action: str
    resource_type: str | None
    resource_id: uuid.UUID | None
    outcome: str
    status_code: int | None
    details: dict[str, Any]


class AuditList(BaseModel):
    items: list[AuditEventOut]
    total: int
    limit: int
    offset: int
