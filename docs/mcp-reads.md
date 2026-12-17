# Read-only Copilot MCP

Tasks #57/#58 provide five Python MCP SDK stdio operations: saved contract/change
reads, transient deterministic comparison, and cited documentation search. They
never invoke agents, approve actions, or persist tasks/comparisons. No HTTP MCP
endpoint is exposed.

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
| `compare_contracts` | `project_id`, `baseline_id`, `candidate_id` (distinct saved UUIDs) | None | Project/version IDs and deterministic `result`; not persisted |
| `search_api_docs` | `project_id`, `query` (1–200 chars), `api_version` (1–100 chars) | `mode` (keyword/default or hybrid), `provider`, `document_type`, `limit` (1–20, default 5) | Ranked hits with source/document IDs, offsets, snippets, scores and truncation |

Example arguments for listing versions:

```json
{"project_id":"11111111-1111-4111-8111-111111111111","offset":0,"limit":20}
```

Replace the synthetic UUID with your configured project. Fetch another page by
increasing `offset`; an empty array means there are no further versions. The
`contract_id` is an immutable version UUID, not its human-readable version label.
`change_id` is the 64-character lowercase hexadecimal ID returned by a saved comparison.

For `compare_contracts`, pass the two UUIDs returned by `list_contract_versions` as
`baseline_id` and `candidate_id`. The existing checksum-pinned oasdiff runner uses
fixed arguments, a 10-second subprocess timeout, bounded input/output and no external
reference fetching. Results include engine/normalization versions and input hashes.
The process creates temporary local engine files and removes them; application
data stays read-only. The database connection is released before comparison runs.
There is no saved comparison ID. To use `get_change_details` later, explicitly save
the comparison through the existing HTTP API/UI; MCP does not create that record.

For `search_api_docs`, ingest documentation through the existing document API first:

```json
{"project_id":"11111111-1111-4111-8111-111111111111","query":"rename customer","api_version":"v2","provider":"demo","document_type":"migration","limit":5}
```

The tool reuses project/version-filtered retrieval and preserves citation provenance.
Empty hits mean no matching evidence, not a failure. `truncated` indicates that the
limit/candidate budget omitted results; narrow the query or filters. Snippets are at
most 2000 characters each. Keyword is the default. Hybrid uses existing compatible
indexed vectors and deterministic RRF; the current embedding provider is synthetic,
not a claim of semantic production quality. No ingestion, indexing, remote URLs,
caller-selected providers/executables, live LLM calls or commands are accepted.

Successful calls return structured content `{"data": ...}` and an equivalent JSON
text block. Tool failures set `isError: true` and return
`{"error":{"code":"..."}}`: `invalid_arguments`, `unknown_tool`,
`project_not_allowed`, `not_found`, `storage_unavailable`, `invalid_stored_data`,
`response_too_large`, `busy`, `timeout`, `comparison_unavailable`, or
`knowledge_unavailable`. Errors do not include SQL, credentials, raw input,
or internal exception messages. MCP protocol/handshake errors remain protocol errors.

## Limits and trust boundary

- The trusted operator binds each process to one project. Every request must match
  that binding, and every object lookup is also project-scoped. Local process access
  is the trust boundary; this is not multi-user authentication or remote authorization.
- Queries use PostgreSQL read-only transactions and existing database
  connection/pool/statement timeouts. At most one tool call executes per process;
  concurrent calls receive `busy` rather than queueing database work.
- Input frames are limited to 16 KiB including the newline. Oversized or invalid
  UTF-8 frames close the connection before JSON parsing; reconnect with valid input.
  More than 32 nested objects or arrays, missing newlines, malformed JSON,
  nonstandard numeric constants and duplicate
  keys within any object also close the session before tool dispatch. Escaped
  spellings of the same key count as duplicates. Valid JSON requests with
  invalid tool arguments still receive structured errors.
- Serialized tool results, including both text and structured representations, are
  limited to 1 MiB. An oversized specification is rejected, never silently truncated;
  use the existing contract API to retrieve it. Metadata pages contain at most 50 rows.
- Contract text and saved evidence remain untrusted data, including text that looks
  like instructions. There are no write tools, external-reference fetching, client
  callbacks, arbitrary URLs, or model calls in this adapter.

Protocol tests cover discovery, schemas, validation, safe failures, size bounds,
project binding, and the actual stdio process. PostgreSQL integration tests cover
all five operations over stdio, transient comparisons, citation preservation,
keyword/hybrid retrieval and project isolation. Required GitHub CI
runs both suites. Dependency locks include a Windows-only marker for `pywin32`;
preserve it when regenerating the locks on Windows so Linux CI remains installable.

Protocol references: [MCP tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)
and [stdio transport](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports).
