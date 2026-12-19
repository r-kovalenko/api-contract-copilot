"""Explicit, read-only local demo MCP clients for project evidence."""

import asyncio
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import anyio
from mcp import ClientSession, types
from pydantic import ValidationError

from app.demo_mcp_schemas import (
    OPERATIONS,
    ChangelogData,
    DependenciesData,
    FileData,
    SearchData,
    SpecificationData,
    VersionData,
    relative,
)
from app.demo_mcp_transport import bounded_stdio
from app.telemetry import operation as trace_operation
from app.telemetry import traced


@dataclass(frozen=True)
class DemoEndpoint:
    """Operator-owned trusted checkout and Python; never accepted from API input."""

    python: Path
    checkout: Path

    def __post_init__(self):
        for value in (self.python, self.checkout):
            if (
                not isinstance(value, Path)
                or not value.is_absolute()
                or str(value).startswith(("\\\\", "//"))
            ):
                raise ValueError("Endpoints must be absolute local paths")
        if not self.python.is_file() or not (self.checkout / "app" / "mcp_server.py").is_file():
            raise ValueError("Demo executable or server not found")


def parse_demo_config(raw: str, limit: int) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate MCP configuration field")
            result[key] = value
        return result

    try:
        if len(raw.encode("utf-8")) > limit:
            raise ValueError
        data = json.loads(raw, object_pairs_hook=unique)
        if not isinstance(data, dict):
            raise ValueError
        return data
    except (ValueError, RecursionError):
        raise ValueError("Invalid MCP configuration") from None


def load_endpoints(raw: str) -> dict[str, DemoEndpoint]:
    """Parse optional operator config. No URLs, command arguments, or custom environment."""
    if not raw:
        return {}
    data = parse_demo_config(raw, 16384)
    if set(data) - set(OPERATIONS):
        raise ValueError("Unknown demo endpoint")
    endpoints = {}
    for name, item in data.items():
        if not isinstance(item, dict) or set(item) != {"python", "checkout"}:
            raise ValueError("Invalid endpoint configuration")
        if any(not isinstance(value, str) or "://" in value for value in item.values()):
            raise ValueError("Only local stdio endpoints are supported")
        endpoints[name] = DemoEndpoint(Path(item["python"]), Path(item["checkout"]))
    return endpoints


@dataclass(frozen=True)
class DemoResult:
    status: Literal["ok", "rejected", "unavailable"]
    data: (
        SpecificationData
        | VersionData
        | ChangelogData
        | SearchData
        | FileData
        | DependenciesData
        | None
    ) = None
    code: str | None = None


def validate_result(endpoint, operation, request, result):
    """Remote schemas/content are evidence, not an extension of our allowlist."""
    cap = 1024 * 1024 if endpoint == "provider" else 256 * 1024
    if len(result.model_dump_json().encode("utf-8")) > cap:
        return DemoResult("unavailable", code="response_too_large")
    if len(result.content) != 1 or not isinstance(result.content[0], types.TextContent):
        raise ValueError("Expected one JSON text result")
    envelope = json.loads(result.content[0].text)
    if envelope != result.structured_content or not isinstance(envelope, dict):
        raise ValueError("Conflicting result envelopes")
    if result.is_error:
        # Never return server-controlled error strings, even when they resemble codes.
        return DemoResult("unavailable", code="server_error")
    if set(envelope) != {"data"}:
        raise ValueError("Unexpected result envelope")
    data = OPERATIONS[endpoint][operation][1].model_validate(envelope["data"])
    if endpoint == "provider":
        version = request.version
        api_version = {"v1": "1.0.0", "v2": "2.0.0"}[version]
        source = (
            "docs/changelog.md" if operation == "get_changelog" else f"contracts/{version}.json"
        )
        if (data.version, data.api_version, data.source_ref) != (version, api_version, source):
            raise ValueError("Provider provenance mismatch")
        if operation == "get_openapi_spec":
            raw = json.dumps(
                data.specification,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            )
            if hashlib.sha256(raw.encode()).hexdigest() != data.sha256:
                raise ValueError("Specification hash mismatch")
        if operation == "get_changelog":
            if (
                data.heading != f"## {api_version}"
                or hashlib.sha256(data.content.encode()).hexdigest() != data.sha256
            ):
                raise ValueError("Changelog provenance mismatch")
    elif operation == "search_code":
        if (data.repository, data.query, data.scope) != (
            request.repository,
            request.query,
            request.scope,
        ) or len(data.hits) > request.limit:
            raise ValueError("Search result scope mismatch")
        for hit in data.hits:
            relative(hit.path)
            if (
                request.scope
                and hit.path != request.scope
                and not hit.path.startswith(request.scope + "/")
            ):
                raise ValueError("Hit outside requested scope")
    elif operation == "get_file":
        if data.path != request.path:
            raise ValueError("File path mismatch")
        expected = list(range(request.start_line, min(request.end_line, data.total_lines) + 1))
        if [line.line for line in data.lines] != expected:
            raise ValueError("File line range mismatch")
    elif operation == "list_dependencies":
        if data.group != request.group or [source.path for source in data.sources] != [
            "pyproject.toml",
            f"requirements-{request.group}.txt",
        ]:
            raise ValueError("Dependency source mismatch")
    return DemoResult("ok", data=data)


class DemoClients:
    """One bounded process per call; only operator-configured synthetic local demos."""

    def __init__(self, endpoints: dict[str, DemoEndpoint], *, timeout: float = 15):
        if set(endpoints) - set(OPERATIONS) or any(
            not isinstance(e, DemoEndpoint) for e in endpoints.values()
        ):
            raise ValueError("Unknown demo endpoint")
        if not 0 < timeout <= 60:
            raise ValueError("Timeout must be between zero and 60 seconds")
        self.endpoints = dict(endpoints)
        self.timeout = timeout
        self._busy: set[str] = set()

    @traced("mcp.client")
    async def call(self, endpoint: str, operation: str, arguments: dict) -> DemoResult:
        trace_operation(operation)
        if endpoint not in OPERATIONS or operation not in OPERATIONS[endpoint]:
            return DemoResult("rejected", code="operation_not_allowed")
        try:
            request = OPERATIONS[endpoint][operation][0].model_validate(arguments)
            if endpoint == "consumer" and request.repository != "consumer":
                raise ValueError("Unknown repository")
            if (
                operation == "get_file"
                and not 1 <= request.end_line - request.start_line + 1 <= 200
            ):
                raise ValueError("Invalid line range")
            if len(request.model_dump_json().encode("utf-8")) > 8192:
                raise ValueError("Request too large")
        except (ValueError, UnicodeError):
            return DemoResult("rejected", code="invalid_arguments")
        if endpoint not in self.endpoints:
            return DemoResult("unavailable", code="not_configured")
        if endpoint in self._busy:
            return DemoResult("unavailable", code="busy")
        self._busy.add(endpoint)
        state = {}
        try:
            with anyio.fail_after(self.timeout):
                async with bounded_stdio(self.endpoints[endpoint], state) as streams:
                    async with ClientSession(
                        *streams, read_timeout_seconds=self.timeout
                    ) as session:
                        await session.initialize()
                        # Use the public low-level request API to avoid validating against
                        # server-supplied JSON schemas. Local models above own the protocol.
                        discovery = await session.send_request(
                            types.ListToolsRequest(), types.ListToolsResult
                        )
                        names = [tool.name for tool in discovery.tools]
                        if (
                            discovery.next_cursor
                            or len(names) != len(set(names))
                            or set(names) != set(OPERATIONS[endpoint])
                        ):
                            return DemoResult("unavailable", code="unexpected_tools")
                        result = await session.send_request(
                            types.CallToolRequest(
                                params=types.CallToolRequestParams(
                                    name=operation, arguments=request.model_dump()
                                )
                            ),
                            types.CallToolResult,
                        )
                        try:
                            return validate_result(endpoint, operation, request, result)
                        except (ValueError, RecursionError):
                            return DemoResult("unavailable", code="invalid_response")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # SDK/task-group exceptions may contain arbitrary remote text. Reduce to
            # fixed local codes at this external-process boundary; never log payloads.
            code = state.get(
                "failure", "timeout" if isinstance(exc, TimeoutError) else "connection_failed"
            )
            if isinstance(exc, (ValueError, ValidationError)):
                code = "invalid_response"
            return DemoResult("unavailable", code=code)
        finally:
            self._busy.discard(endpoint)
