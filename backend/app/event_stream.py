"""Bounded SSE connections over committed, project-scoped event records."""

import asyncio
import time

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app.contracts import require_project
from app.db.analyses import get_analysis
from app.db.event_log import latest, page
from app.db.session import session_scope
from app.db.workflows import get_session, workflow
from app.event_schemas import EventRecord

POLL_SECONDS = 1
HEARTBEAT_SECONDS = 10
LIFETIME_SECONDS = 30
MAX_EVENTS = 200


def prefix(project_id, analysis_id=None, session_id=None):
    scope = (
        f"analysis.{analysis_id}"
        if analysis_id
        else f"session.{session_id}"
        if session_id
        else "all"
    )
    return f"{project_id}:{scope}:"


def parse_cursor(value, scope):
    if value is None:
        return 0
    if not value.startswith(scope):
        raise HTTPException(422, "Cursor belongs to another stream or is malformed")
    number = value[len(scope) :]
    if (
        not number.isascii()
        or not number.isdecimal()
        or len(number) > 10
        or str(int(number)) != number
        or int(number) > 2147483647
    ):
        raise HTTPException(422, "Invalid event cursor")
    return int(number)


def batch(engine, project_id, cursor, principal, analysis_id=None, session_id=None):
    with session_scope(engine) as db:
        require_project(db, project_id)
        terminal = False
        if analysis_id is not None and get_analysis(db, project_id, analysis_id) is None:
            raise HTTPException(404, "Analysis not found in this project")
        if session_id is not None:
            if get_session(db, project_id, session_id) is None:
                raise HTTPException(404, "Session not found in this project")
            terminal = workflow(db, project_id, session_id).status in {"completed", "failed"}
        if cursor > latest(db, project_id):
            raise HTTPException(422, "Cursor is ahead of the event log")
        records = [
            EventRecord.model_validate(row)
            for row in page(db, project_id, cursor, principal, analysis_id, session_id)
        ]
    return records, terminal


def frame(record, scope):
    return (
        f"id: {scope}{record.sequence}\nevent: {record.data.kind}\n"
        f"data: {record.model_dump_json()}\n\n"
    )


async def stream(
    request, engine, project_id, cursor, principal, initial, analysis_id=None, session_id=None
):
    scope = prefix(project_id, analysis_id, session_id)
    started = time.monotonic()
    heartbeat = started
    sent = 0
    records, terminal = initial
    yield "retry: 1000\n\n"
    try:
        while True:
            for record in records:
                if await request.is_disconnected():
                    return
                yield frame(record, scope)
                cursor = record.sequence
                sent += 1
                if sent >= MAX_EVENTS or time.monotonic() - started >= LIFETIME_SECONDS:
                    yield 'event: stream_end\ndata: {"reason":"reconnect"}\n\n'
                    return
            if terminal and len(records) < 50:
                yield 'event: stream_end\ndata: {"reason":"terminal"}\n\n'
                return
            if await request.is_disconnected():
                return
            if time.monotonic() - started >= LIFETIME_SECONDS:
                yield 'event: stream_end\ndata: {"reason":"reconnect"}\n\n'
                return
            if time.monotonic() - heartbeat >= HEARTBEAT_SECONDS:
                yield ": heartbeat\n\n"
                heartbeat = time.monotonic()
            if len(records) < 50:
                await asyncio.sleep(POLL_SECONDS)
            records, terminal = await run_in_threadpool(
                batch, engine, project_id, cursor, principal, analysis_id, session_id
            )
    except (SQLAlchemyError, ValueError, HTTPException):
        # This transient control frame has no ID: reconnect replays durable events.
        yield 'event: transport_error\ndata: {"code":"stream_unavailable"}\n\n'
