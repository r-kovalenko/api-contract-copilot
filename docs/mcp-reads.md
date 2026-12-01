# Read-only Copilot MCP

Task #57 adds a Python MCP SDK stdio server to the existing backend. It reads saved
contracts and deterministic comparison evidence. It does not run comparisons,
search documents, invoke agents, approve actions, or create tasks. Those operations
are separate milestones. No HTTP MCP endpoint is exposed.

## Start with existing project data

Follow the root README to clone, configure, build, migrate, and start the project.
Create a project, upload two versions, and save a comparison in the UI. Copy the
project UUID from its API response (the local API docs are at
`http://localhost:8000/docs`). Contract and comparison UUIDs come from their saved
API responses; change IDs come from the comparison's `result.changes`.

Configure your MCP client's stdio command with:

- Command: `docker`
- Working directory: your cloned repository directory
- Arguments: `compose`, `exec`, `-T`, `-e`,
  `COPILOT_MCP_PROJECT_ID=<your-project-uuid>`, `backend`, `python`, `-m`, `app.mcp_server`

Rebuild the backend after checking out this feature. The process uses the backend
container's existing server-side database environment; do not copy credentials
into client configuration or committed files. `-T` is required: terminal formatting
must not enter the JSON-RPC stream. Stop/disconnect the client to end its process.

For a native Python installation, install `backend/requirements-runtime.txt`, set
the existing server-only database environment and `COPILOT_MCP_PROJECT_ID`, then
run `python -m app.mcp_server` from `backend/`. A missing or invalid configuration
fails closed. Do not launch the stdio server as an interactive shell prompt: it
expects an MCP client to initialize the connection.

## Tools and schemas

Use `tools/list` to discover the typed input and output JSON schemas. UUIDs are
JSON strings. Unknown fields and malformed identifiers are rejected.

| Tool | Required input | Optional input | Result under `data` |
| --- | --- | --- | --- |
| `get_contract` | `project_id`, `contract_id` | None | Metadata and full saved `specification` |
| `list_contract_versions` | `project_id` | `offset` (0–100000, default 0), `limit` (1–50, default 20) | Metadata array, newest first; no specifications |
| `get_change_details` | `project_id`, `comparison_id`, `change_id` | None | Saved deterministic change, rule, severity, operation, and evidence |

Example arguments for listing versions:

```json
{"project_id":"11111111-1111-4111-8111-111111111111","offset":0,"limit":20}
```

Replace the synthetic UUID with your configured project. Fetch another page by
increasing `offset`; an empty array means there are no further versions. The
`contract_id` is an immutable version UUID, not its human-readable version label.
`change_id` is the 64-character lowercase hexadecimal ID returned by a saved comparison.

Successful calls return structured content `{"data": ...}` and an equivalent JSON
text block. Tool failures set `isError: true` and return
`{"error":{"code":"..."}}`: `invalid_arguments`, `unknown_tool`,
`project_not_allowed`, `not_found`, `storage_unavailable`, `invalid_stored_data`,
`response_too_large`, or `busy`. Errors do not include SQL, credentials, raw input,
or internal exception messages. MCP protocol/handshake errors remain protocol errors.

## Limits and trust boundary

- The trusted operator binds each process to one project. Every request must match
  that binding, and every object lookup is also project-scoped. Local process access
  is the trust boundary; this is not multi-user authentication or remote authorization.
- Queries use PostgreSQL read-only transactions, no autoflush, and existing database
  connection/pool/statement timeouts. At most one tool call executes per process;
  concurrent calls receive `busy` rather than queueing database work.
- Input frames are limited to 16 KiB including the newline. Oversized or invalid
  UTF-8 frames close the connection before JSON parsing; reconnect with valid input.
- Serialized tool results, including both text and structured representations, are
  limited to 1 MiB. An oversized specification is rejected, never silently truncated;
  use the existing contract API to retrieve it. Metadata pages contain at most 50 rows.
- Contract text and saved evidence remain untrusted data, including text that looks
  like instructions. There are no write tools, external-reference fetching, client
  callbacks, arbitrary URLs, or model calls in this adapter.

Protocol tests cover discovery, schemas, validation, safe failures, size bounds,
project binding, and the actual stdio process. PostgreSQL integration tests cover
saved contract/change reads and cross-project object isolation. Required GitHub CI
runs both suites. Dependency locks include a Windows-only marker for `pywin32`;
preserve it when regenerating the locks on Windows so Linux CI remains installable.

Protocol references: [MCP tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)
and [stdio transport](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports).
