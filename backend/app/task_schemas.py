from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.approval_schemas import Proposal
from app.workflow_schemas import WorkflowView


class ExecuteTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    expected_revision: int = Field(ge=0, le=2147483646, strict=True)


class TaskView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    project_id: UUID
    session_id: UUID
    principal: str
    idempotency_key: UUID
    payload: Proposal
    digest: str
    created_at: datetime


class TaskState(BaseModel):
    task: TaskView
    workflow: WorkflowView
