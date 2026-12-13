"""Exact immutable task proposals and decisions; no task execution occurs here."""

import hashlib
import json
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException

from app.approval_schemas import ApprovalState, ApprovalView, Proposal, TaskPayload
from app.db.approvals import get_approval, insert_approval
from app.db.migration_plans import get_plan
from app.db.models import Clarification, WorkflowExecution
from app.db.workflows import workflow
from app.migration_schemas import MigrationPlan
from app.telemetry import metric, span, traced
from app.workflow_schemas import WorkflowView
from app.workflow_service import require_session


def payload_digest(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
            "utf-8"
        )
    ).hexdigest()


def checkpoint(state, status, reason):
    state.status = status
    state.reason = reason
    state.revision += 1
    state.updated_at = datetime.now(UTC)


def snapshot(row, state):
    return ApprovalState(
        approval=ApprovalView.model_validate(row), workflow=WorkflowView.model_validate(state)
    )


def require_owner(row, principal):
    if row is None or row.principal != principal:
        raise HTTPException(404, "Approval not found for this principal and session")


def read(db, project_id, session_id, principal):
    require_session(db, project_id, session_id, lock=True)
    row = get_approval(db, project_id, session_id)
    require_owner(row, principal)
    return snapshot(row, workflow(db, project_id, session_id))


@traced("approval.create")
def create(db, project_id, session_id, principal, data):
    require_session(db, project_id, session_id, lock=True)
    state = workflow(db, project_id, session_id)
    old = get_approval(db, project_id, session_id)
    if old is not None:
        require_owner(old, principal)
        if old.plan_id != data.plan_id:
            raise HTTPException(409, "Proposal is immutable; create a new session")
        return snapshot(old, state)
    if (
        state.status != "running"
        or state.revision != data.expected_revision
        or db.get(WorkflowExecution, session_id) is not None
    ):
        raise HTTPException(409, "Session cannot propose a task in its current state")
    clarification = db.get(Clarification, session_id)
    if clarification and any(
        not clarification.context.get(k) for k in ("consumer_scope", "success_criteria")
    ):
        raise HTTPException(409, "Required clarification must be answered first")
    plan = get_plan(db, project_id, data.plan_id)
    if plan is None:
        raise HTTPException(404, "Migration plan not found in this project")
    if state.analysis_id is not None and state.analysis_id != plan.analysis_id:
        raise HTTPException(409, "Plan must match the session analysis")
    parsed = MigrationPlan.model_validate(plan.plan)
    payload = Proposal(
        project_id=project_id,
        session_id=session_id,
        plan_id=plan.id,
        principal=principal,
        task=TaskPayload.model_validate(parsed.proposed_task.model_dump()),
    ).model_dump(mode="json")
    now = datetime.now(UTC)
    row = insert_approval(
        db,
        session_id=session_id,
        project_id=project_id,
        plan_id=plan.id,
        principal=principal,
        payload=payload,
        digest=payload_digest(payload),
        status="pending",
        created_at=now,
        expires_at=now + timedelta(minutes=15),
    )
    state.analysis_id = plan.analysis_id
    checkpoint(state, "waiting_for_approval", "Review the exact task proposal before deciding")
    db.flush()
    result = snapshot(row, state)
    db.commit()
    return result


@traced("approval.decide")
def decide(db, project_id, session_id, principal, data):
    require_session(db, project_id, session_id, lock=True)
    row = get_approval(db, project_id, session_id)
    require_owner(row, principal)
    state = workflow(db, project_id, session_id)
    if row.digest != data.digest or payload_digest(row.payload) != row.digest:
        raise HTTPException(409, "Proposal digest changed; reload the exact proposal")
    payload = Proposal.model_validate(row.payload)
    if (payload.project_id, payload.session_id, payload.plan_id, payload.principal) != (
        project_id,
        session_id,
        row.plan_id,
        principal,
    ):
        raise HTTPException(409, "Proposal binding is invalid")
    target = "approved" if data.decision == "approve" else "rejected"
    if row.decision_request_id == data.request_id and row.status == target:
        return snapshot(row, state)
    if (
        row.status != "pending"
        or state.status != "waiting_for_approval"
        or state.revision != data.expected_revision
    ):
        raise HTTPException(409, "Approval is stale or already decided")
    now = datetime.now(UTC)
    with span("approval.wait"):
        metric("approval.wait_ms", max(0, (now - row.created_at).total_seconds() * 1000))
    if now >= row.expires_at:
        row.status = "expired"
        checkpoint(state, "failed", "Approval expired; create a new session and proposal")
        db.commit()
        raise HTTPException(409, "Approval expired")
    row.status, row.decision_request_id, row.decided_at = target, data.request_id, now
    checkpoint(
        state,
        "waiting_for_approval" if target == "approved" else "failed",
        "Decision saved; execution is a separate step"
        if target == "approved"
        else "Task proposal rejected",
    )
    db.flush()
    result = snapshot(row, state)
    db.commit()
    return result
