# Diagnose a local run in Jaeger

Use Docker Desktop and the local .env described in the README. Run these commands
from the repository root. The override starts a collector and an in-memory Jaeger
instance. Only the Jaeger UI is published, on loopback. Use synthetic data on a
trusted workstation because the UI has no authentication.

```powershell
docker compose -f compose.yaml -f compose.tracing.yaml up -d --build
docker compose -f compose.yaml -f compose.tracing.yaml exec backend python -m app.trace_smoke
docker compose -f compose.yaml -f compose.tracing.yaml logs --tail 30 backend
```

The smoke command performs a read against a missing synthetic repository. It
checks that Jaeger links `demo.check` → `tool.dispatch` → `retrieval.code`
through parent references in one trace. The tool must show rejection and the
search must show failure. The check fails if the synthetic query appears.
Open the printed link or visit http://127.0.0.1:16686 and select
`api-contract-copilot`. For a real demo request, paste its X-Trace-ID into
Jaeger's trace lookup. Each JSON diagnostic line on stderr includes trace_id,
span_id, span, outcome and duration_ms. Match the trace ID across lines.

* For a failed tool, expand tool.dispatch and retrieval.code. A rejected alias
  means the repository was unavailable to this project. Check the configured
  aliases. An unavailable result calls for checking the service or timeout.
* For a slow model, compare model.generate with model.openai. Inspect the last
  model.attempt, reported token counts and model.retry backoff spans. The fake
  provider works offline. No live credentials are needed for this walkthrough.
* For an approval, save the decision request's trace ID and the separate execution
  request's ID. Read approval.wait_ms on approval.wait for elapsed human wait.
  The span itself covers measurement only. Find approval.resume and task.execute
  on the execution trace. Verify task state before retrying a failed request.

Export runs only with COPILOT_LOCAL_TRACING=1, using the fixed internal collector
address, no proxy or redirects. A background processor queues 512 spans and sends
up to 64 per batch every 500 ms. On overload or collector outage traces can be
lost. A trace_export_failed line indicates a failed batch, including an HTTP
200 response reporting rejected spans or an invalid or oversized JSON reply
(over 16 KiB). A warning with zero rejections counts as accepted. The exporter
discards collector messages and does not replay partially accepted batches.
Check collector and
Jaeger logs and rerun the smoke command once ready. Application operations do
not wait for delivery. The collector uses the internal Compose network and
Jaeger loses traces when stopped. Avoid sharing logs or trace IDs publicly.

In the comparison screen, expand **Analysis trace ID** after saving an analysis
or reopening a saved run. Paste the ID into local Jaeger to find the original
analysis request. Historical records may lack an ID. An ID can exist even when
export was disabled or the trace has expired.

Return to the normal stack with the following commands. Database volumes remain.

```powershell
docker compose -f compose.yaml -f compose.tracing.yaml down
docker compose up -d
```
