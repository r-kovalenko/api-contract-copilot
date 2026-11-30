from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app import task_service as service
from app.principal import current_principal
from app.projects import Database
from app.task_schemas import ExecuteTask, TaskState

Principal = Annotated[str, Depends(current_principal)]
router = APIRouter(
    prefix="/api/projects/{project_id}/sessions/{session_id}/migration-task",
    tags=["migration tasks"],
)


@router.post("", response_model=TaskState)
def execute(
    project_id: UUID, session_id: UUID, data: ExecuteTask, db: Database, principal: Principal
):
    return service.execute(db, project_id, session_id, principal, data)


@router.get("", response_model=TaskState)
def read(project_id: UUID, session_id: UUID, db: Database, principal: Principal):
    return service.read(db, project_id, session_id, principal)
