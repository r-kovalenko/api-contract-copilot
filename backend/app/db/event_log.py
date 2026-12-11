"""Transactional outbox for application unit-of-work changes; no external delivery."""

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app.db.models import (
    AnalysisRun,
    ApprovalRequest,
    Clarification,
    EventCursor,
    MigrationPlanRecord,
    MigrationTask,
    SessionEvent,
    SessionMessage,
    ToolRun,
    WorkflowState,
)
from app.event_schemas import (
    ApprovalEvent,
    ErrorEvent,
    MessageEvent,
    PlanEvent,
    ReportEvent,
    SourceEvent,
    TaskEvent,
    ToolEvent,
    WorkflowEvent,
)

TRACKED = (
    AnalysisRun,
    ApprovalRequest,
    Clarification,
    MigrationPlanRecord,
    MigrationTask,
    SessionMessage,
    ToolRun,
    WorkflowState,
)


def capture(db, flush_context, instances):
    db.info["event_changes"] = [
        row
        for row in [*db.new, *db.dirty]
        if isinstance(row, TRACKED)
        and (row in db.new or db.is_modified(row, include_collections=False))
    ]


def events_for(row):
    if isinstance(row, AnalysisRun):
        sources = [row.change_id]
        sources += [h["id"] for h in (row.report.get("code") or {}).get("hits", [])]
        sources += [h["source_id"] for h in (row.report.get("knowledge") or {}).get("hits", [])]
        sources += [s["id"] for s in (row.report.get("mcp") or {}).get("sources", [])]
        return [
            ReportEvent(resource_id=row.id),
            SourceEvent(resource_id=row.id, source_ids=list(dict.fromkeys(sources))),
        ]
    if isinstance(row, SessionMessage):
        return [MessageEvent(resource_id=row.id, sequence=row.sequence)]
    if isinstance(row, MigrationPlanRecord):
        return [PlanEvent(resource_id=row.id, category="migration")]
    if isinstance(row, Clarification):
        return [PlanEvent(resource_id=row.session_id, category="clarification")]
    if isinstance(row, ToolRun):
        return [ToolEvent(resource_id=row.id, operation=row.operation, status=row.status)]
    if isinstance(row, ApprovalRequest):
        return [
            ApprovalEvent(
                resource_id=row.session_id, status=row.status, consumed=row.consumed_at is not None
            )
        ]
    if isinstance(row, MigrationTask):
        return [TaskEvent(resource_id=row.id)]
    if isinstance(row, WorkflowState):
        result = [
            WorkflowEvent(resource_id=row.session_id, status=row.status, revision=row.revision)
        ]
        if row.status == "failed":
            result.append(ErrorEvent(resource_id=row.session_id))
        return result
    return []


def publish(db, flush_context):
    # Allocate under a per-project transactional row lock. Later IDs cannot commit
    # ahead of earlier IDs, so a reconnect cursor cannot skip a delayed commit.
    rows = db.info.pop("event_changes", [])
    connection = db.connection()
    for row in sorted(rows, key=lambda r: str(r.project_id)):
        for data in events_for(row):
            connection.execute(
                insert(EventCursor)
                .values(project_id=row.project_id, sequence=0)
                .on_conflict_do_nothing()
            )
            sequence = connection.scalar(
                update(EventCursor)
                .where(EventCursor.project_id == row.project_id)
                .values(sequence=EventCursor.sequence + 1)
                .returning(EventCursor.sequence)
            )
            analysis_id = (
                row.id if isinstance(row, AnalysisRun) else getattr(row, "analysis_id", None)
            )
            session_id = getattr(row, "session_id", None)
            if analysis_id is None and session_id is not None:
                analysis_id = connection.scalar(
                    select(WorkflowState.analysis_id).where(WorkflowState.session_id == session_id)
                )
            connection.execute(
                insert(SessionEvent).values(
                    project_id=row.project_id,
                    sequence=sequence,
                    analysis_id=analysis_id,
                    session_id=session_id,
                    principal=getattr(row, "principal", None),
                    data=data.model_dump(mode="json"),
                )
            )


def latest(db, project_id):
    return db.scalar(select(EventCursor.sequence).where(EventCursor.project_id == project_id)) or 0


def page(db, project_id, cursor, principal, analysis_id=None, session_id=None):
    query = select(SessionEvent).where(
        SessionEvent.project_id == project_id,
        SessionEvent.sequence > cursor,
        (SessionEvent.principal.is_(None) | (SessionEvent.principal == principal)),
    )
    if analysis_id is not None:
        query = query.where(SessionEvent.analysis_id == analysis_id)
    if session_id is not None:
        query = query.where(SessionEvent.session_id == session_id)
    return db.scalars(query.order_by(SessionEvent.sequence).limit(50)).all()
