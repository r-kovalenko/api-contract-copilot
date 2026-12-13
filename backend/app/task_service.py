"""Atomic internal task creation; never performs external writes or executes task text."""

from datetime import UTC, datetime

from fastapi import HTTPException

from app.approval_schemas import Proposal
from app.approval_service import checkpoint, payload_digest, require_owner
from app.db.approvals import get_approval
from app.db.tasks import get_task, insert_task
from app.db.workflows import workflow
from app.task_schemas import TaskState, TaskView
from app.telemetry import traced
from app.workflow_schemas import WorkflowView
from app.workflow_service import require_session


def snapshot(task, state):
    return TaskState(
        task=TaskView.model_validate(task), workflow=WorkflowView.model_validate(state)
    )


def read(db, project_id, session_id, principal):
    require_session(db, project_id, session_id, lock=True)
    task = get_task(db, project_id, session_id, principal)
    if task is None:
        raise HTTPException(404, "Migration task not found for this principal and session")
    return snapshot(task, workflow(db, project_id, session_id))


@traced("approval.resume")
@traced("task.execute")
def execute(db, project_id, session_id, principal, data):
    require_session(db, project_id, session_id, lock=True)
    approval = get_approval(db, project_id, session_id)
    require_owner(approval, principal)
    state = workflow(db, project_id, session_id)
    if approval.status != "approved" or approval.decision_request_id is None:
        raise HTTPException(409, "An explicit approved decision is required")
    if data.digest != approval.digest or payload_digest(approval.payload) != approval.digest:
        raise HTTPException(409, "Approved payload digest does not match")
    payload = Proposal.model_validate(approval.payload)
    if (payload.project_id, payload.session_id, payload.plan_id, payload.principal) != (
        project_id,
        session_id,
        approval.plan_id,
        principal,
    ):
        raise HTTPException(409, "Approved payload binding does not match")
    existing = get_task(db, project_id, session_id, principal)
    if existing is not None:
        if (
            approval.consumed_at is None
            or state.status != "completed"
            or existing.digest != data.digest
            or existing.payload != approval.payload
        ):
            raise HTTPException(409, "Task checkpoint is inconsistent")
        return snapshot(existing, state)
    if (
        approval.consumed_at is not None
        or state.status != "waiting_for_approval"
        or state.revision != data.expected_revision
    ):
        raise HTTPException(409, "Approval consumed or workflow changed; reload before retrying")
    now = datetime.now(UTC)
    if now >= approval.expires_at:
        raise HTTPException(409, "Approval expired before execution; create a new proposal")
    task = insert_task(
        db,
        project_id=project_id,
        session_id=session_id,
        principal=principal,
        idempotency_key=session_id,
        payload=payload.model_dump(mode="json"),
        digest=approval.digest,
        created_at=now,
    )
    approval.consumed_at = now
    checkpoint(state, "completed", "Approved internal migration task created")
    db.flush()
    result = snapshot(task, state)
    db.commit()
    return result
