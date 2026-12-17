# Resumable typed event transport

GET one of these endpoints to stream committed events:

- `/api/projects/{project_id}/events`
- `/api/projects/{project_id}/analyses/{analysis_id}/events`
- `/api/projects/{project_id}/sessions/{session_id}/events`

The analysis/session must belong to the project. Approval and task events additionally
filter by the trusted server principal used by the approval API. Other events follow
the existing local project scope. This remains a local single-user preview, not a
multi-user authorization layer. No frontend cards are added in this step (#56).

```powershell
curl.exe -N "http://localhost:8000/api/projects/$projectId/sessions/$sessionId/events"
# Copy the entire last received id; do not construct or increment it.
curl.exe -N -H "Last-Event-ID: $lastEventId" "http://localhost:8000/api/projects/$projectId/sessions/$sessionId/events"
```

Use `?after=...` for a first connection with a saved cursor. Native EventSource sends
`Last-Event-ID` on reconnect. Supplying both is allowed only if identical. IDs include
the project, stream scope, and monotonically increasing project sequence; a cursor
from another stream, malformed/negative sequence or future sequence returns 422.
IDs need not be contiguous in filtered streams. Resume returns events strictly after
the last ID. Clients should also deduplicate IDs if delivery is interrupted between
receiving an event and saving their cursor. This is replayable delivery, not exactly-once
client processing. Preserve the cursor across connection rotation and transport errors.

## Envelope and union

Each durable frame has `id`, `event` (the kind below), and JSON `data` containing
`project_id`, `sequence`, nullable `analysis_id`/`session_id`, `created_at`, and typed
`data`. `EventRecord` and its discriminated `EventData` union are defined in
`backend/app/event_schemas.py`; unknown kinds and extra payload fields are rejected.

| Kind | Typed data in addition to kind/resource_id | Meaning |
| --- | --- | --- |
| message | sequence | Saved session message reference |
| plan | category: migration or clarification | Saved plan/context reference |
| source | source_ids | Citation IDs from a saved analysis |
| tool | operation, status | Completed persisted read-tool attempt |
| report | none | Saved impact report reference |
| approval | status, consumed | Exact proposal/decision state changed |
| workflow | status, revision | Persisted workflow checkpoint |
| task | none | Saved internal migration task reference |
| error | code: workflow_failed | Workflow ended as failed, including cancellation |

Payloads contain application-owned metadata and resource references, never executable
HTML or JavaScript. Load current resource details through existing project-scoped APIs.
An older event is a notification, not a historical resource snapshot or authority to
approve/execute. Tool results and message/document text remain in their existing APIs.
The stream does not initiate analysis, approve anything, or alter workflow state.

## Transactional ordering and recovery

The application `session_scope` unit of work captures relevant ORM changes at flush.
Event insertion and counter allocation occur in the same database transaction as those
changes. Rollback removes both; an idempotent no-op retry emits no duplicate event.
The project counter is locked until commit, preventing a higher ID from committing
ahead of an earlier ID. Application requests write a single project per transaction.
Direct SQL outside this unit of work is not an event producer.

Migration `0013_session_events` adds `EventCursor` / `event_cursors` (project FK and last
sequence) and `SessionEvent` / `session_events` (project/sequence primary key, optional
analysis/session composite FKs, optional principal, typed JSON data and timestamp).
Events survive restart and are retained without pruning in this MVP. Existing records
are not backfilled: load their current state first, then subscribe for new changes.
Migration downgrade deletes event history; discard saved cursors after a reset/downgrade.

## Connection limits and controls

Each database read buffers at most 50 events, closes its transaction/connection, then
streams that bounded batch. Polls occur every second when caught up. Connections rotate
after 30 seconds or 200 events; there is no per-client unbounded queue. Slow clients do
not keep a database transaction open. Disconnect/cancellation closes the generator and
does not cancel analysis/workflow work. The production DB pool/query timeouts still apply.

- `retry: 1000` requests a one-second reconnect delay.
- `: heartbeat` comments are emitted every 10 seconds while waiting.
- `event: stream_end` with `{"reason":"reconnect"}` requests connection rotation.
- `event: stream_end` with `{"reason":"terminal"}` ends a completed/failed session after its events drain; the client should close EventSource.
- `event: transport_error` with `{"code":"stream_unavailable"}` closes a failed connection; retry using the last durable ID.

Control frames and heartbeat comments have no ID and are not persisted. Project and
analysis streams can receive later related activity and do not terminate when one
session ends. Pre-stream wrong-project/missing resources return 404, bad cursors 422,
and unavailable storage 503. After HTTP 200, failures use the sanitized transport_error
frame instead. Responses set `text/event-stream`, `Cache-Control: no-cache, no-store`
and `X-Accel-Buffering: no`; the existing Nginx proxy honors the buffering header.

In **Live activity**, expand an event's trace ID to look up its originating
request in local Jaeger. Replayed events retain the original ID. Missing or
malformed IDs are hidden without interrupting playback. Keep trace IDs private.
