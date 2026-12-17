# Content-free workflow tracing

Task #61 adds explicit OpenTelemetry spans and trace correlation to the local
application. There is **no exporter enabled by default**: no telemetry is sent
over the network, printed, or retained in memory after a span ends. The optional
[local collector and Jaeger walkthrough](local-jaeger.md) enables export and correlated logs.

## Correlate a run

Run the normal database migration (`python -m alembic upgrade head`) and start the
backend. Every HTTP response carries an `X-Trace-ID` header. A valid W3C version-00
`traceparent` continues that trace. Duplicate headers, malformed values and zero IDs
start a fresh trace. HTTP spans label 4xx responses as `rejected` and 5xx responses
as `failed` with error status. Response bodies stay out of traces. The trace ID is
diagnostic metadata, never an identity, permission, or project selector. Baggage
and tracestate are not imported.

```powershell
curl.exe -i http://localhost:8000/api/health
```

New saved analyses expose their originating `trace_id`; history reads preserve
that ID even though the GET request has its own response trace. Durable execution
views expose the starting trace and each recorded attempt's trace ID. A resumed
execution uses the new request's trace and records `workflow.origin_trace_id` to
correlate it with the start, including across process restarts. This does not keep
a span open while waiting for user approval.

SSE records include their original persisted `trace_id`. Reconnecting replays that
same value; the stream connection itself has a separate HTTP span/header. Streaming
work and FastAPI thread-pool work retain the request context. Old records remain
readable with `trace_id: null`.

## Instrumentation and limits

| Boundary | Spans / metadata |
| --- | --- |
| HTTP and SSE | Request lifetime, status code, trace ID |
| Analysis, evidence, migration, clarification | Fixed agent names, outcome, gap counts |
| Durable workflow | Start, claim, resume, pause/cancel; starting trace correlation |
| Tool dispatch and deterministic comparison | Fixed operation name, outcome and duration |
| Code/document retrieval and embedding | Counts and bounded opaque evidence IDs |
| Model calls | Host boundary and concrete provider spans; attempt count and reported input/output tokens |
| MCP | Local client calls and Copilot server read dispatch; allowlisted operations and availability |
| Approval/task execution | Create, decide and execute; elapsed approval wait in milliseconds |

Each Copilot MCP call creates one `mcp.server` span, including busy responses.
Only the five registered tool names appear as operations. Unknown names and
arguments stay out of the span.

The SDK supplies start/end timestamps and parent/span IDs. All explicit spans are
sampled so new instrumented agent/tool runs have IDs even without an exporter.
Token usage is recorded only when a provider returns bounded nonnegative numeric
counts; offline fakes do not invent usage. The attempt attribute is the last
attempt number, not a separate event for each attempt. Retrieval IDs are limited
to 20 UUID/hash-shaped references. Spans are limited to 16 attributes, 128
characters per value, no events, and one link.

Only fixed names, allowlisted operations/outcomes, numeric counts and opaque IDs
are emitted. Request URLs/query strings, headers, credentials, prompts, document
text, code snippets, arbitrary model errors, exception messages and stack traces
are never added to these spans. No automatic HTTP/SQL/SDK instrumentation or
environment-derived resource labels are enabled. This boundary does not change
unrelated server logging; never place secrets in URLs or source files.

The current implementation does not send trace context to the external model
provider or across the child demo-server stdio boundary. The local MCP client
call is correlated; the independently launched demo process is not represented
as a linked remote span. See the local walkthrough for export limits.

## Storage and validation

Migration `0015_trace_correlation` adds nullable 32-character `trace_id` columns
to `analysis_runs`, `tool_runs`, `workflow_executions`, and `session_events`.
It does not rewrite historical records. Downgrade drops only these correlation
columns; application evidence remains intact. ORM writes within an instrumented
operation inherit its current trace; manual database inserts outside that context
may have no trace.

Tests capture spans in an in-memory test exporter and verify parent propagation,
concurrent isolation, durations, bounded usage/retrieval metadata and failure
status without sensitive content or exception events. PostgreSQL tests verify
saved-report, resumed-attempt and SSE correlation, migration round trips, and
replay compatibility. Tests and mandatory CI use synthetic data and fake models.

```powershell
.venv\Scripts\python.exe -m pytest backend/tests/test_telemetry.py
```
