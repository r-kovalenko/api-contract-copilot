import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError

from app import event_stream
from app.event_schemas import EventRecord, ReportEvent


class Request:
    def __init__(self, disconnected=False):
        self.disconnected = disconnected

    async def is_disconnected(self):
        return self.disconnected


def record(project, sequence=1):
    return EventRecord(
        project_id=project,
        sequence=sequence,
        analysis_id=uuid4(),
        session_id=None,
        created_at=datetime.now(UTC),
        data=ReportEvent(resource_id=uuid4()),
    )


def collect(generator):
    async def run():
        return [frame async for frame in generator]

    return asyncio.run(run())


def test_cursor_rejects_wrong_scope_and_invalid_numbers():
    scope = event_stream.prefix(uuid4())
    for value in (
        "garbage",
        scope + "-1",
        scope + "01",
        scope + "2147483648",
        scope + "",
        scope + "١",
    ):
        with pytest.raises(HTTPException):
            event_stream.parse_cursor(value, scope)
    assert event_stream.parse_cursor(scope + "12", scope) == 12
    assert event_stream.parse_cursor(None, scope) == 0


def test_event_union_rejects_unknown_types():
    data = record(uuid4()).model_dump(mode="json")
    data["data"] = {"kind": "execute_html", "resource_id": str(uuid4())}
    with pytest.raises(ValidationError):
        EventRecord.model_validate(data)


def test_stream_disconnect_and_bounded_delivery(monkeypatch):
    project = uuid4()
    initial = ([record(project, i) for i in range(1, 4)], False)
    monkeypatch.setattr(event_stream, "MAX_EVENTS", 2)
    disconnected = collect(event_stream.stream(Request(True), None, project, 0, "local", initial))
    assert disconnected == ["retry: 1000\n\n"]
    frames = collect(event_stream.stream(Request(), None, project, 0, "local", initial))
    assert len([f for f in frames if f.startswith("id:")]) == 2
    assert '"reason":"reconnect"' in frames[-1]
    assert frames[1].startswith(f"id: {project}:all:1\n")


def test_stream_heartbeat_and_sanitized_terminal_error(monkeypatch):
    monkeypatch.setattr(event_stream, "HEARTBEAT_SECONDS", 0)
    monkeypatch.setattr(event_stream, "POLL_SECONDS", 0)

    def fail(*args):
        raise OperationalError("private", {}, Exception("secret"))

    monkeypatch.setattr(event_stream, "batch", fail)
    frames = collect(event_stream.stream(Request(), None, uuid4(), 0, "local", ([], False)))
    assert ": heartbeat\n\n" in frames
    assert "transport_error" in frames[-1] and "secret" not in "".join(frames)
    assert "id:" not in frames[-1]


def test_terminal_and_idle_timeout_frames(monkeypatch):
    frames = collect(event_stream.stream(Request(), None, uuid4(), 0, "local", ([], True)))
    assert '"reason":"terminal"' in frames[-1]
    monkeypatch.setattr(event_stream, "LIFETIME_SECONDS", 0)
    frames = collect(event_stream.stream(Request(), None, uuid4(), 0, "local", ([], False)))
    assert '"reason":"reconnect"' in frames[-1]


def test_generator_cancellation_propagates(monkeypatch):
    async def cancel():
        generator = event_stream.stream(Request(), None, uuid4(), 0, "local", ([], False))
        await anext(generator)
        with pytest.raises(asyncio.CancelledError):
            await generator.athrow(asyncio.CancelledError())
        await generator.aclose()

    asyncio.run(cancel())
