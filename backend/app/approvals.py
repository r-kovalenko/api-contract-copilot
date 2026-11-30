from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app import approval_service as service
from app.approval_schemas import ApprovalCreate, ApprovalState, Decision
from app.principal import current_principal
from app.projects import Database

Principal = Annotated[str, Depends(current_principal)]
router = APIRouter(
    prefix="/api/projects/{project_id}/sessions/{session_id}/approval", tags=["approvals"]
)


@router.post("", response_model=ApprovalState)
def create(
    project_id: UUID, session_id: UUID, data: ApprovalCreate, db: Database, principal: Principal
):
    return service.create(db, project_id, session_id, principal, data)


@router.get("", response_model=ApprovalState)
def read(project_id: UUID, session_id: UUID, db: Database, principal: Principal):
    return service.read(db, project_id, session_id, principal)


@router.post("/decision", response_model=ApprovalState)
def decide(project_id: UUID, session_id: UUID, data: Decision, db: Database, principal: Principal):
    return service.decide(db, project_id, session_id, principal, data)
