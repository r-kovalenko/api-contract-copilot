"""Send a synthetic failed tool call and verify the trace through Jaeger."""

import sys
import time

import httpx

from app.code_search import RepositorySearch
from app.telemetry import local, provider, span, trace_id
from app.tool_registry import ToolRegistry


def verified_chain(payload, identifier):
    """Match the synthetic request, rejected tool and failed search in one trace."""
    try:
        (trace,) = payload["data"]
        chain = []
        for name in ("demo.check", "tool.dispatch", "retrieval.code"):
            (match,) = (s for s in trace["spans"] if s["operationName"] == name)
            chain.append(match)
        root, tool, search = chain
        if any(s["traceID"] != identifier for s in chain):
            return False
        if len({s["spanID"] for s in chain}) != 3:
            return False
        for child, parent in ((tool, root), (search, tool)):
            parents = [r for r in child["references"] if r["refType"] == "CHILD_OF"]
            (ref,) = parents
            if ref["traceID"] != identifier or ref["spanID"] != parent["spanID"]:
                return False
        return all(
            any(tag["key"] == "outcome" and tag["value"] == outcome for tag in record["tags"])
            for record, outcome in ((tool, "rejected"), (search, "failed"))
        )
    except (ValueError, KeyError, TypeError):
        return False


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
                    if "synthetic-private-query" in response.text:
                        sys.exit("Unexpected query in telemetry")
                    if verified_chain(response.json(), identifier):
                        print(f"http://127.0.0.1:16686/trace/{identifier}")
                        return
            except (httpx.HTTPError, ValueError, RecursionError):
                pass
            time.sleep(1)
    sys.exit("Synthetic tool trace unavailable in Jaeger")


if __name__ == "__main__":
    main()
