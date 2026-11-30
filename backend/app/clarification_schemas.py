from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.workflow_schemas import WorkflowView


class Context(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    consumer_scope: str | None = Field(default=None, min_length=1, max_length=1000)
    success_criteria: str | None = Field(default=None, min_length=1, max_length=1000)
    notes: str | None = Field(default=None, min_length=1, max_length=1000)

    @field_validator("consumer_scope", "success_criteria", "notes")
    @classmethod
    def safe_text(cls, value):
        if value is not None and any(ord(c) == 0 or 0xD800 <= ord(c) <= 0xDFFF for c in value):
            raise ValueError("Invalid text")
        return value


class ClarificationStart(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request: str = Field(min_length=1, max_length=2000)
    expected_revision: int = Field(ge=0, le=2147483646, strict=True)
    context: Context = Field(default_factory=Context)

    @field_validator("request")
    @classmethod
    def safe_text(cls, value):
        return Context.safe_text(value)


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    expected_revision: int = Field(ge=0, le=2147483646, strict=True)
    context: Context

    @model_validator(mode="after")
    def nonempty(self):
        if not self.context.model_dump(exclude_none=True):
            raise ValueError("Provide at least one answer or follow-up note")
        return self


class ClarificationView(BaseModel):
    workflow: WorkflowView
    request: str
    plan: list[str]
    context: Context
    missing_required: list[Literal["consumer_scope", "success_criteria"]]
    questions: list[str]
