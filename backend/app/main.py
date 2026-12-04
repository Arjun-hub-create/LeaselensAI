from fastapi import FastAPI

from app.api.v1.approvals import router as approvals_router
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
from app.core.config import settings

app = FastAPI(title=settings.app_name)

app.include_router(health_router, prefix=settings.api_prefix)
app.include_router(auth_router, prefix=settings.api_prefix)
app.include_router(properties_router, prefix=settings.api_prefix)
app.include_router(ledger_router, prefix=settings.api_prefix)
app.include_router(overdue_router, prefix=settings.api_prefix)
app.include_router(property_facts_router, prefix=settings.api_prefix)
app.include_router(documents_router, prefix=settings.api_prefix)
app.include_router(reviews_router, prefix=settings.api_prefix)
app.include_router(expiries_router, prefix=settings.api_prefix)
app.include_router(evaluations_router, prefix=settings.api_prefix)
app.include_router(knowledge_router, prefix=settings.api_prefix)
app.include_router(workflows_router, prefix=settings.api_prefix)
app.include_router(approvals_router, prefix=settings.api_prefix)
app.include_router(jobs_router, prefix=settings.api_prefix)