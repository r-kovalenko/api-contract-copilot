from uuid import UUID

from fastapi import APIRouter

from app import clarification_service as service
from app.clarification_schemas import Answer, ClarificationStart, ClarificationView
from app.projects import Database

router = APIRouter(
    prefix="/api/projects/{project_id}/sessions/{session_id}/clarification", tags=["clarification"]
)


@router.post("", response_model=ClarificationView)
def start(project_id: UUID, session_id: UUID, data: ClarificationStart, db: Database):
    return service.start(db, project_id, session_id, data)


@router.get("", response_model=ClarificationView)
def read(project_id: UUID, session_id: UUID, db: Database):
    return service.read(db, project_id, session_id)


@router.post("/answers", response_model=ClarificationView)
def answer(project_id: UUID, session_id: UUID, data: Answer, db: Database):
    return service.answer(db, project_id, session_id, data)
