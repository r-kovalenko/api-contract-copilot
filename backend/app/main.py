from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from app.analyses import router as analyses_router
from app.approvals import router as approvals_router
from app.clarifications import router as clarification_router
from app.comparisons import router as comparisons_router
from app.contracts import router as contracts_router
from app.db.readiness import database_ready
from app.db.session import get_engine
from app.deployment import deployed
from app.documents import router as documents_router
from app.embeddings import router as embeddings_router
from app.events import router as events_router
from app.knowledge_api import router as knowledge_router
from app.migration_plans import router as migration_plans_router
from app.orchestration_api import router as execution_router
from app.origin_guard import OriginGuard
from app.projects import router
from app.request_limits import ProjectBodyLimit
from app.tasks import router as tasks_router
from app.telemetry import TraceRequests
from app.workflows import router as workflows_router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if deployed():
        # Validate injected settings and CA without connecting. Readiness probes connectivity.
        get_engine()
    yield


app = FastAPI(title="API Contract Copilot", version="0.1.0", lifespan=lifespan)
app.add_middleware(ProjectBodyLimit)
app.add_middleware(OriginGuard)
app.add_middleware(TraceRequests)
app.include_router(router)
app.include_router(events_router)
app.include_router(tasks_router)
app.include_router(approvals_router)
app.include_router(clarification_router)
app.include_router(execution_router)
app.include_router(workflows_router)
app.include_router(contracts_router)
app.include_router(comparisons_router)
app.include_router(documents_router)
app.include_router(embeddings_router)
app.include_router(knowledge_router)
app.include_router(analyses_router)
app.include_router(migration_plans_router)


class HealthResponse(BaseModel):
    status: str
    service: str


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Process liveness remains available even when PostgreSQL is unavailable."""
    return HealthResponse(status="ok", service="api-contract-copilot")


@app.get("/api/ready", response_model=HealthResponse)
def ready() -> HealthResponse:
    """Require a reachable database at the expected migration revision with pgvector."""
    try:
        if database_ready(get_engine()):
            return HealthResponse(status="ready", service="api-contract-copilot")
    except (SQLAlchemyError, ValueError):
        # Driver exceptions can contain credentials or host details. Return no raw exception text.
        pass
    raise HTTPException(status_code=503, detail="Database is not ready")
