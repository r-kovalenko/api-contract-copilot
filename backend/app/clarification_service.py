"""Atomic clarification checkpoints. User context never grants execution permission."""

import json
from datetime import UTC, datetime

from fastapi import HTTPException

from app.clarification_schemas import ClarificationView, Context
from app.db import workflows as repository
from app.db.models import Clarification, SessionMessage, WorkflowExecution
from app.telemetry import traced
from app.workflow_schemas import WorkflowView
from app.workflow_service import require_session

QUESTIONS = {
    "consumer_scope": "Which consumer or integration is in scope?",
    "success_criteria": "What behavior and acceptance criteria must the migration preserve?",
}
PLAN = [
    "Confirm the consumer scope and success criteria",
    "Review contract and consumer evidence",
    "Prepare an advisory migration proposal",
]


def state_for(db, project_id, session_id):
    require_session(db, project_id, session_id, lock=True)
    return db.get(Clarification, session_id), repository.workflow(db, project_id, session_id)


def snapshot(row, state):
    context = Context.model_validate(row.context)
    missing = [key for key in QUESTIONS if getattr(context, key) is None]
    return ClarificationView(
        workflow=WorkflowView.model_validate(state),
        request=row.request["request"],
        plan=row.request["plan"],
        context=context,
        missing_required=missing,
        questions=[QUESTIONS[key] for key in missing],
    )


def checkpoint(row, state):
    waiting = any(not row.context.get(key) for key in QUESTIONS)
    state.status = "waiting_for_user" if waiting else "running"
    state.reason = (
        "Required clarification is missing"
        if waiting
        else "Clarification context saved; ready to resume"
    )
    state.revision += 1
    state.updated_at = datetime.now(UTC)


def read(db, project_id, session_id):
    row, state = state_for(db, project_id, session_id)
    if row is None:
        raise HTTPException(404, "Clarification not found")
    return snapshot(row, state)


@traced("agent.clarification.start")
def start(db, project_id, session_id, data):
    row, state = state_for(db, project_id, session_id)
    initial = {
        "request": data.request,
        "context": data.context.model_dump(exclude_none=True),
        "plan": PLAN,
    }
    if row is not None:
        if row.request != initial:
            raise HTTPException(
                409, "Clarification request is immutable; use answers for follow-up"
            )
        return snapshot(row, state)
    if (
        state.status != "running"
        or state.revision != data.expected_revision
        or db.get(WorkflowExecution, session_id) is not None
    ):
        raise HTTPException(409, "Session cannot start clarification in its current state")
    row = Clarification(
        session_id=session_id, project_id=project_id, request=initial, context=initial["context"]
    )
    db.add(row)
    checkpoint(row, state)
    db.flush()
    result = snapshot(row, state)
    db.commit()
    return result


@traced("agent.clarification.answer")
def answer(db, project_id, session_id, data):
    row, state = state_for(db, project_id, session_id)
    if row is None:
        raise HTTPException(404, "Clarification not found")
    content = json.dumps(
        {"clarification_context": data.context.model_dump(exclude_none=True)},
        sort_keys=True,
        ensure_ascii=False,
    )
    old = repository.duplicate_message(db, session_id, data.request_id)
    if len(content) > 4000:
        raise HTTPException(422, "Serialized answer exceeds message limit")
    if old is not None:
        if old.content != content or old.role != "user" or str(data.request_id) not in row.receipts:
            raise HTTPException(409, "Request ID already used for different content")
        return snapshot(row, state)
    if (
        state.revision != data.expected_revision
        or state.status not in {"running", "waiting_for_user"}
        or db.get(WorkflowExecution, session_id) is not None
    ):
        raise HTTPException(409, "Session changed or execution started; reload before answering")
    sequence = repository.next_sequence(db, session_id)
    if sequence > 1000:
        raise HTTPException(409, "Session message limit reached")
    row.context = {**row.context, **data.context.model_dump(exclude_none=True)}
    row.receipts = [*row.receipts, str(data.request_id)]
    db.add(
        SessionMessage(
            project_id=project_id,
            session_id=session_id,
            request_id=data.request_id,
            sequence=sequence,
            role="user",
            content=content,
        )
    )
    checkpoint(row, state)
    db.flush()
    result = snapshot(row, state)
    db.commit()
    return result
