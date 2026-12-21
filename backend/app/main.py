from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from app.api.v1.agents import router as agents_router
from app.api.v1.approvals import router as approvals_router
from app.api.v1.audit import router as audit_router
from app.api.v1.auth import router as auth_router
from app.api.v1.documents import router as documents_router
from app.api.v1.evaluations import router as evaluations_router
from app.api.v1.expiries import router as expiries_router
from app.api.v1.health import router as health_router
from app.api.v1.jobs import router as jobs_router
from app.api.v1.knowledge import router as knowledge_router
from app.api.v1.ledger import router as ledger_router
from app.api.v1.overdue import router as overdue_router
from app.api.v1.properties import router as properties_router
from app.api.v1.property_facts import router as property_facts_router
from app.api.v1.reviews import router as reviews_router
from app.api.v1.workflows import router as workflows_router
from app.audit import audit_request
from app.core.config import settings
from app.core.limits import (
    DEFAULT_BODY_LIMIT_BYTES,
    UPLOAD_OVERHEAD_BYTES,
    BodySizeLimitMiddleware,
)
from app.core.rate_limit import LoginRateLimiter


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    application.state.login_limiter = LoginRateLimiter()
    yield

app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_middleware(
    BodySizeLimitMiddleware,
    default_limit=DEFAULT_BODY_LIMIT_BYTES,
    rules=[(f"{settings.api_prefix}/documents", settings.max_upload_bytes + UPLOAD_OVERHEAD_BYTES)],
)

AUDITED = [Depends(audit_request)]

app.include_router(health_router, prefix=settings.api_prefix)
app.include_router(auth_router, prefix=settings.api_prefix, dependencies=AUDITED)
app.include_router(properties_router, prefix=settings.api_prefix, dependencies=AUDITED)
app.include_router(ledger_router, prefix=settings.api_prefix, dependencies=AUDITED)
app.include_router(overdue_router, prefix=settings.api_prefix, dependencies=AUDITED)
app.include_router(property_facts_router, prefix=settings.api_prefix, dependencies=AUDITED)
app.include_router(documents_router, prefix=settings.api_prefix, dependencies=AUDITED)
app.include_router(reviews_router, prefix=settings.api_prefix, dependencies=AUDITED)
app.include_router(expiries_router, prefix=settings.api_prefix, dependencies=AUDITED)
app.include_router(evaluations_router, prefix=settings.api_prefix, dependencies=AUDITED)
app.include_router(knowledge_router, prefix=settings.api_prefix, dependencies=AUDITED)
app.include_router(workflows_router, prefix=settings.api_prefix, dependencies=AUDITED)
app.include_router(approvals_router, prefix=settings.api_prefix, dependencies=AUDITED)
app.include_router(agents_router, prefix=settings.api_prefix, dependencies=AUDITED)
app.include_router(audit_router, prefix=settings.api_prefix, dependencies=AUDITED)
app.include_router(jobs_router, prefix=settings.api_prefix, dependencies=AUDITED)