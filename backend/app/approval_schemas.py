from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.workflow_schemas import WorkflowView


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ApprovalCreate(Input):
    plan_id: UUID
    expected_revision: int = Field(ge=0, le=2147483646, strict=True)


class Decision(Input):
    request_id: UUID
    decision: Literal["approve", "reject"]
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    expected_revision: int = Field(ge=0, le=2147483646, strict=True)


class TaskPayload(Input):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=2000)
    source_ids: list[str] = Field(min_length=1, max_length=20)


class Proposal(Input):
    version: Literal[1] = 1
    operation: Literal["create_migration_task"] = "create_migration_task"
    project_id: UUID
    session_id: UUID
    plan_id: UUID
    principal: str = Field(min_length=1, max_length=100)
    task: TaskPayload


class ApprovalView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    session_id: UUID
    project_id: UUID
    plan_id: UUID
    principal: str
    payload: Proposal
    digest: str
    status: Literal["pending", "approved", "rejected", "expired"]
    created_at: datetime
    expires_at: datetime
    decided_at: datetime | None
    decision_request_id: UUID | None
    consumed_at: datetime | None


class ApprovalState(BaseModel):
    approval: ApprovalView
    workflow: WorkflowView
