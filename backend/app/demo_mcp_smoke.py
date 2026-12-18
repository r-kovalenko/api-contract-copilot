"""Run all six read-only demo operations with explicit operator configuration."""

import asyncio
import os

from app.demo_mcp_clients import DemoClients, load_endpoints


async def run() -> int:
    try:
        clients = DemoClients(load_endpoints(os.environ.get("DEMO_MCP_ENDPOINTS", "")))
    except (ValueError, OSError):
        print("Invalid DEMO_MCP_ENDPOINTS configuration")
        return 1
    calls = [
        ("provider", "get_openapi_spec", {"version": "v1"}),
        ("provider", "get_api_version", {"version": "v2"}),
        ("provider", "get_changelog", {"version": "v2"}),
        ("consumer", "search_code", {"repository": "consumer", "query": "customer"}),
        ("consumer", "get_file", {"repository": "consumer", "path": "app/client.py"}),
        ("consumer", "list_dependencies", {"repository": "consumer"}),
    ]
    failed = False
    for endpoint, operation, arguments in calls:
        result = await clients.call(endpoint, operation, arguments)
        # Only fixed local names/status codes; never print repository content or paths.
        print(f"{endpoint}.{operation}: {result.status} {result.code or ''}".rstrip())
        failed |= result.status != "ok"
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
