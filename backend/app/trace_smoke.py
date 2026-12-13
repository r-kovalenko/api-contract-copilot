"""Send a synthetic failed tool call and verify the trace through Jaeger."""

import sys
import time

import httpx

from app.code_search import RepositorySearch
from app.telemetry import local, provider, span, trace_id
from app.tool_registry import ToolRegistry


def main():
    if not local:
        sys.exit("Enable the local tracing override first")
    with span("demo.check"):
        identifier = trace_id()
        ToolRegistry(RepositorySearch({})).invoke(
            {
                "operation": "search_code",
                "repository": "missing",
                "query": "synthetic-private-query",
            }
        )
    provider.force_flush(timeout_millis=5000)
    with httpx.Client(trust_env=False, timeout=2) as client:
        for _ in range(20):
            try:
                response = client.get(f"http://jaeger:16686/api/traces/{identifier}")
                if response.status_code == 200:
                    records = response.json()["data"][0]["spans"]
                    if "synthetic-private-query" in response.text:
                        sys.exit("Unexpected query in telemetry")
                    if any(
                        s["operationName"] == "tool.dispatch"
                        and s["traceID"] == identifier
                        and any(
                            t["key"] == "outcome" and t["value"] == "rejected" for t in s["tags"]
                        )
                        for s in records
                    ):
                        print(f"http://127.0.0.1:16686/trace/{identifier}")
                        return
            except httpx.HTTPError:
                pass
            time.sleep(1)
    sys.exit("Synthetic tool trace unavailable in Jaeger")


if __name__ == "__main__":
    main()
