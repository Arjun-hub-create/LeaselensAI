"""The audit log: who did what, when, and how it went.

It records state-changing API requests and sign-ins. It never stores request bodies, query strings,
passwords, tokens, email addresses or document text.
"""

import logging
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DbSession, find_membership
from app.core.config import settings
from app.core.security import hash_token
from app.models import AuditLog, UserSession

logger = logging.getLogger("leaselens.audit")

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
SKIPPED_SUFFIXES = ("/auth/login",)
MAX_DETAIL_KEYS = 10
MAX_DETAIL_CHARS = 100

ACTION_NAMES: dict[tuple[str, str], str] = {
    ("POST", "/auth/logout"): "auth.logout",
    ("POST", "/properties"): "property.create",
    ("PATCH", "/properties/{property_id}"): "property.update",
    ("POST", "/properties/{property_id}/ledger"): "ledger.add_entry",
    ("POST", "/documents"): "document.upload",
    ("PATCH", "/documents/{document_id}"): "document.set_property",
    ("PATCH", "/documents/{document_id}/fields/{field_id}"): "document.field_decision",
    ("POST", "/documents/{document_id}/approve"): "document.approve",
    ("POST", "/documents/{document_id}/reject"): "document.reject",
    ("POST", "/knowledge/query"): "knowledge.ask",
    ("POST", "/workflows/{code}/runs"): "workflow.run",
    ("POST", "/approvals/{approval_id}/decision"): "approval.decide",
    ("POST", "/agents/sessions"): "agent.session_create",
    ("POST", "/agents/sessions/{session_id}/messages"): "agent.message",
}


def route_action(method: str, template: str) -> str:
    path = template.removeprefix(settings.api_prefix)
    return ACTION_NAMES.get((method, path), f"{method} {path}")[:120]


def resource_from_path(template: str, path_params: dict[str, Any]) -> tuple[str | None, UUID | None]:
    segments = [part for part in template.removeprefix(settings.api_prefix).split("/") if part]
    for index, segment in enumerate(segments):
        if index == 0 or not (segment.startswith("{") and segment.endswith("}")):
            continue
        try:
            return segments[index - 1], UUID(str(path_params.get(segment[1:-1])))
        except (ValueError, TypeError):
            continue
    return (segments[0] if segments else None), None


def outcome_for(status_code: int) -> str:
    return "denied" if status_code in (401, 403) else "failed"


def safe_details(details: dict[str, Any] | None) -> dict[str, Any]:
    safe: dict[str, Any] = {}
    for key, value in list((details or {}).items())[:MAX_DETAIL_KEYS]:
        name = str(key)[:40]
        if isinstance(value, str):
            safe[name] = value[:MAX_DETAIL_CHARS]
        elif isinstance(value, bool | int | float) or value is None:
            safe[name] = value
    return safe


def record_audit(
    db: Session,
    *,
    workspace_id: UUID | None,
    actor_user_id: UUID | None,
    action: str,
    outcome: str,
    actor_role: str | None = None,
    resource_type: str | None = None,
    resource_id: UUID | None = None,
    status_code: int | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    try:
        with Session(bind=db.get_bind()) as audit_db:
            audit_db.add(
                AuditLog(
                    workspace_id=workspace_id,
                    actor_user_id=actor_user_id,
                    actor_role=actor_role,
                    action=action[:120],
                    resource_type=resource_type[:60] if resource_type else None,
                    resource_id=resource_id,
                    outcome=outcome,
                    status_code=status_code,
                    details_json=safe_details(details),
                )
            )
            audit_db.commit()
    except Exception as error:  # noqa: BLE001 - the audit log must never break the request
        logger.error("audit write failed (%s)", type(error).__name__)


def resolve_actor(db: Session, request: Request) -> tuple[UUID | None, UUID | None, str | None]:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        return None, None, None
    session = db.execute(
        select(UserSession).where(
            UserSession.token_hash == hash_token(token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > datetime.now(UTC),
        )
    ).scalar_one_or_none()
    if session is None:
        return None, None, None
    membership = find_membership(db, session.user_id)
    if membership is None:
        return session.user_id, None, None
    workspace, role = membership
    return session.user_id, workspace.id, role


def audit_request(request: Request, db: DbSession) -> Iterator[None]:
    route = request.scope.get("route")
    template = str(getattr(route, "path", "") or request.url.path)
    if request.method in SAFE_METHODS or template.endswith(SKIPPED_SUFFIXES):
        yield
        return

    user_id, workspace_id, role = resolve_actor(db, request)
    outcome, status_code = "ok", None
    try:
        yield
    except HTTPException as error:
        outcome, status_code = outcome_for(error.status_code), error.status_code
        raise
    except RequestValidationError:
        outcome, status_code = "failed", 422
        raise
    except Exception:
        outcome, status_code = "failed", 500
        raise
    finally:
        resource_type, resource_id = resource_from_path(template, dict(request.path_params))
        record_audit(
            db,
            workspace_id=workspace_id,
            actor_user_id=user_id,
            actor_role=role,
            action=route_action(request.method, template),
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            status_code=status_code,
        )
