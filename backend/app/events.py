from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from app import event_stream
from app.db.session import get_engine
from app.principal import current_principal

router = APIRouter(tags=["events"])


@router.get("/api/projects/{project_id}/events")
@router.get("/api/projects/{project_id}/analyses/{analysis_id}/events")
@router.get("/api/projects/{project_id}/sessions/{session_id}/events")
async def events(
    request: Request,
    project_id: UUID,
    principal: Annotated[str, Depends(current_principal)],
    analysis_id: UUID | None = None,
    session_id: UUID | None = None,
    after: Annotated[str | None, Query(max_length=150)] = None,
    last_event_id: Annotated[str | None, Header(max_length=150)] = None,
):
    if after is not None and last_event_id is not None and after != last_event_id:
        raise HTTPException(422, "Conflicting reconnect cursors")
    scope = event_stream.prefix(project_id, analysis_id, session_id)
    cursor = event_stream.parse_cursor(last_event_id if last_event_id is not None else after, scope)
    try:
        engine = get_engine()
        initial = await run_in_threadpool(
            event_stream.batch, engine, project_id, cursor, principal, analysis_id, session_id
        )
    except (SQLAlchemyError, ValueError):
        raise HTTPException(503, "Event storage is unavailable") from None
    return StreamingResponse(
        event_stream.stream(
            request, engine, project_id, cursor, principal, initial, analysis_id, session_id
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-store", "X-Accel-Buffering": "no"},
    )
