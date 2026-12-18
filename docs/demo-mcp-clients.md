# Bounded demo MCP clients

Issue #59 adds an internal client boundary and a command-line smoke demo. The
[analysis integration](mcp-analysis.md) adds project-scoped evidence gathering. No API accepts
MCP destinations or executable paths from a browser, model, or retrieved document.

The supported endpoints are the synthetic provider and consumer repositories,
launched over **local stdio** with their own Python environments. HTTP/SSE, URLs,
remote hosts, custom shell commands, and environment overrides are not supported.
Nothing is launched unless an operator explicitly configures a local checkout.
Use unique JSON keys throughout both configuration variables. Duplicate project
IDs, endpoint names, paths or version keys invalidate the configuration before
launch. The smoke command reports the setting name without exposing its contents.

## Run locally

Follow each demo README to clone it and install its locked dependencies in its own
`.venv`. Install the main backend dependencies as described in the root README.
The integration check in CI uses these reviewed revisions:

| Repository | Revision |
| --- | --- |
| api-provider-demo | `d38ce364596aab9b15605add5a22471f6e60d2ea` |
| api-consumer-demo | `d299b3043f56417b938f3e8eab28185bc575775a` |

From the main repository on PowerShell, adjust these absolute paths to your clones:

```powershell
$env:DEMO_MCP_ENDPOINTS = @{
    provider = @{
        python = 'C:\projects\api-provider-demo\.venv\Scripts\python.exe'
        checkout = 'C:\projects\api-provider-demo'
    }
    consumer = @{
        python = 'C:\projects\api-consumer-demo\.venv\Scripts\python.exe'
        checkout = 'C:\projects\api-consumer-demo'
    }
} | ConvertTo-Json -Compress
Set-Location backend
..\.venv\Scripts\python.exe -m app.demo_mcp_smoke
```

On Linux/macOS use absolute `.../.venv/bin/python` paths and export the same JSON
as `DEMO_MCP_ENDPOINTS`. The smoke command prints one status per operation and exits
nonzero if any operation fails. It requires no API keys, cloud resources, database,
or running HTTP servers. Its child processes do not inherit this configuration.

## Protocol and resource boundaries

| Endpoint | Allowed operations |
| --- | --- |
| provider | `get_openapi_spec`, `get_api_version`, `get_changelog` |
| consumer | `search_code`, `get_file`, `list_dependencies` |

Client-owned Pydantic schemas validate requests and responses; server discovery
cannot add operations. Results retain fingerprints and source references. Provider
version/source identities and specification/changelog hashes are checked; consumer
results must match the requested repository, search scope, file range, or dependency
group and metadata paths. Fingerprints from the server are provenance, not proof
that a compromised checkout is truthful. Remote JSON schemas are never executed.

The default deadline is 15 seconds for startup, discovery, and a single call
combined (configurable up to 60 seconds in trusted code). Cleanup adds at most two
seconds. There are no automatic retries and at most one in-flight call per endpoint
per client instance. Each call owns a fresh process, closed after success, failure,
timeout, or cancellation. POSIX process groups are killed during cleanup; on Windows
the owned demo Python process is terminated. The trusted demos do not spawn children.

The raw reader caps frames at 1 MiB + 64 KiB, total session traffic at 2 MiB and
32 messages, before SDK parsing. Requests are at most 16 KiB on the wire. Validated
tool results are capped at 1 MiB for provider and 256 KiB for consumer. File reads
are limited to 200 lines and code searches to 100 hits.

Results are `ok` with typed data, `rejected` for disallowed/invalid requests, or
`unavailable` with a fixed local code (`not_configured`, `busy`, `timeout`,
`connection_failed`, `unexpected_tools`, `invalid_response`, `response_too_large`,
or `server_error`). No raw server error text, stderr, or repository content is printed
by the smoke command. Unavailability must become an evidence gap, never evidence of
no impact, when analysis integration is added.

The executable and checkout are **trusted operator code**, not a sandbox for
arbitrary repositories. They run with the current user's filesystem/network rights.
Only platform process variables (`PATH`, `SYSTEMROOT`, `WINDIR`, `TEMP`, `TMP`) are
inherited; application credentials, AWS keys, tokens, `PYTHONPATH`, and `PYTHONHOME`
are not. Python user-site imports are disabled. Keep credentials out of demo files
and environment paths. Use isolated OS/container execution before supporting
untrusted servers. Do not point this learning demo at real data.

## Validation

```powershell
.venv\Scripts\python.exe -m pytest backend/tests/test_demo_mcp_clients.py
```

Synthetic peers exercise protocol failures, response caps, input restrictions,
timeouts, concurrency, and cancellation. CI also runs all six operations against
separate environments for the pinned real demos. Existing security gates remain
enabled.
