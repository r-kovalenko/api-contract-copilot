from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.workflow_schemas import State


class Reference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_id: UUID


class MessageEvent(Reference):
    kind: Literal["message"] = "message"
    sequence: int


class PlanEvent(Reference):
    kind: Literal["plan"] = "plan"
    category: Literal["migration", "clarification"]


class SourceEvent(Reference):
    kind: Literal["source"] = "source"
    source_ids: list[str] = Field(max_length=20)


class ToolEvent(Reference):
    kind: Literal["tool"] = "tool"
    operation: Literal["search_code", "search_knowledge", "gather_demo_evidence"]
    status: Literal["ok", "rejected", "unavailable"]


class ReportEvent(Reference):
    kind: Literal["report"] = "report"


class ApprovalEvent(Reference):
    kind: Literal["approval"] = "approval"
    status: Literal["pending", "approved", "rejected", "expired"]
    consumed: bool


class WorkflowEvent(Reference):
    kind: Literal["workflow"] = "workflow"
    status: State
    revision: int


class TaskEvent(Reference):
    kind: Literal["task"] = "task"


class ErrorEvent(Reference):
    kind: Literal["error"] = "error"
    code: Literal["workflow_failed"] = "workflow_failed"


EventData = Annotated[
    MessageEvent
    | PlanEvent
    | SourceEvent
    | ToolEvent
    | ReportEvent
    | ApprovalEvent
    | WorkflowEvent
    | TaskEvent
    | ErrorEvent,
    Field(discriminator="kind"),
]


class EventRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")
    trace_id: str | None = None
    project_id: UUID
    sequence: int
    analysis_id: UUID | None
    session_id: UUID | None
    created_at: datetime
    data: EventData
