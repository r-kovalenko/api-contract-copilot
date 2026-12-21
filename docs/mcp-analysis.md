# MCP evidence in saved impact analysis

This checkpoint connects the [bounded demo clients](demo-mcp-clients.md) to saved
impact reports and the durable read-only orchestrator. It uses synthetic local
repositories and the existing fake model by default. It does not deploy servers
or modify consumer code.

## Enable one project

Install the two demos in separate environments using the linked client guide.
Upload their `contracts/v1.json` and `contracts/v2.json` to a project as `v1` and
`v2`, create a comparison, and select a change. Keep the exact provider contracts:
provider metadata is accepted only when its canonical specification fingerprint
matches the saved candidate contract.

For a **native Python backend**, configure its PowerShell environment before
starting Uvicorn. Substitute the saved project UUID and your absolute paths:

```powershell
$projectId = 'YOUR-PROJECT-UUID'
$env:COPILOT_MCP_PROJECTS = @{
    $projectId = @{
        endpoints = @{
            provider = @{
                python = 'C:\projects\api-provider-demo\.venv\Scripts\python.exe'
                checkout = 'C:\projects\api-provider-demo'
            }
            consumer = @{
                python = 'C:\projects\api-consumer-demo\.venv\Scripts\python.exe'
                checkout = 'C:\projects\api-consumer-demo'
            }
        }
        versions = @{ v1 = 'v1'; v2 = 'v2' }
    }
} | ConvertTo-Json -Depth 5 -Compress
$env:LLM_PROVIDER = 'fake'
```

The `versions` map binds saved contract labels to the provider's `v1`/`v2` fixtures.
The API cannot set endpoints, paths, or this mapping. Projects absent from the map
retain their existing local-code/document analysis behavior. Invalid configuration
fails with a sanitized error. `DEMO_MCP_ENDPOINTS` alone only configures the smoke
command and never grants application projects access. Native Windows paths cannot
be passed into the default Linux Compose container; containerized MCP execution
would require separately installed, trusted environments and mounts.

In Comparison, choose **Analyze this change**, use repository alias `consumer`,
and search for a literal such as `customer`. Open the saved impact report. The
source panel includes provider metadata, changelog excerpts, consumer matches,
and file context, with source IDs, paths and SHA-256 fingerprints. Citation buttons
navigate to these sources. Source text is escaped and cannot authorize tools.

## Gathering and partial availability

Two independent sequences run concurrently: provider specification then changelog;
consumer search then the first matching file's next 20 lines. Each call has a
10-second deadline plus bounded cleanup; there are at most four calls, no hidden
retry, five code hits, and three additional MCP sources (2,000 characters each).
The model receives only the existing bounded 500-byte excerpts. Consumer file
fingerprints must agree with the preceding search. If the first file read fails
or the digest changes, the report discards the search batch. Rerun the analysis
against a stable checkout to refresh the evidence. Limited context and truncated
excerpts are recorded as gaps. A textual match is only potential impact.

Provider mismatch or failure preserves successful consumer evidence; consumer
failure preserves successful provider evidence and leaves `code: null` and no
affected files. The report is `partial` and includes an explicit `mcp_*` gap.
An unavailable server is never converted to a successful empty search, and MCP
consumer failure does not silently fall back to a configured local repository.
No repository selection means consumer calls are skipped with the usual selection
gap. Unmapped provider versions produce a gap without querying that endpoint.

Saved JSON includes optional `report.mcp` with typed sources, bounded code results,
and gaps. Old reports remain readable with `mcp: null`; reading history never
recontacts a server. Deterministic comparison severity is unchanged. No migration
is needed for these JSON snapshots.

## Durable orchestrator

An execution plan can include this registered read-only step:

```json
{
  "operation": "gather_demo_evidence",
  "query": "customer",
  "version": "v2",
  "candidate_sha256": "CANONICAL_CANDIDATE_SHA256"
}
```

Use the 64-character SHA-256 of canonical JSON (sorted keys, compact separators,
UTF-8) for `candidate_sha256`. This supplied digest is a consistency assertion,
not an authorization grant; endpoint access still comes only from the owning
project configuration. Saved impact analysis derives it from the authorized
database contract automatically. Durable runs checkpoint partial evidence and
preserve its source IDs and gaps through resume/read APIs and activity events.

Run `python -m alembic upgrade head` before using this operation. Migration
`0014_mcp_tool_evidence` extends the existing `tool_runs.operation` check constraint;
no table or column is added. Downgrade refuses while MCP tool runs exist, to avoid
silently deleting recorded evidence. Back up and deliberately archive/remove
those runs and associated execution plans before reverting to older code.

## Verification

Each consumer hit must include the literal query and have a unique ID. When
the first hit's file is available at the same hash, its snippet must match
the returned line at the reported column. A contradiction drops the consumer
search result and records `mcp_consumer_search_mismatch`. Provider evidence
remains available. This consistency check cannot authenticate the peer.

Unit tests cover independent endpoint failure, candidate mismatch, changed files,
project isolation, operation dispatch and summary provenance. PostgreSQL tests
cover immutable saved reports, durable MCP results and safe downgrade behavior.
CI uses the same pinned demo revisions as #59, uploads both real fixtures, then
runs saved analysis with both servers available, either server exiting and both
exiting. A simultaneous outage must preserve both gaps in the saved report and
migration plan, with no MCP sources or affected files.
All model tests stay offline. The client remains a launcher of trusted local code,
not a sandbox for arbitrary MCP servers.
