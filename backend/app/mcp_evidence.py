"""Project-scoped, bounded orchestration of synthetic demo evidence."""

import asyncio
import hashlib
import json
import os
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.code_search import SearchResult
from app.demo_mcp_clients import DemoClients, load_endpoints


class MCPSource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    endpoint: Literal["provider", "consumer"]
    operation: str
    source_ref: str
    sha256: str
    text: str = Field(max_length=2000)


class MCPEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sources: list[MCPSource] = Field(default_factory=list, max_length=3)
    code: SearchResult | None = None
    evidence_gaps: list[str] = Field(default_factory=list)


def fingerprint(specification: dict) -> str:
    raw = json.dumps(
        specification, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def project_demo_config(project_id):
    """Only this project's operator configuration can grant access to either demo."""
    raw = os.environ.get("COPILOT_MCP_PROJECTS", "{}")
    if len(raw.encode()) > 65536:
        raise ValueError("Invalid MCP configuration")
    mapping = json.loads(raw)
    if not isinstance(mapping, dict):
        raise ValueError("Invalid MCP configuration")
    selected = mapping.get(str(project_id))
    if selected is None:
        return None
    if not isinstance(selected, dict) or set(selected) != {"endpoints", "versions"}:
        raise ValueError("Invalid MCP configuration")
    versions = selected["versions"]
    if (
        not isinstance(versions, dict)
        or len(versions) > 20
        or any(
            not isinstance(k, str) or len(k) > 100 or v not in ("v1", "v2")
            for k, v in versions.items()
        )
    ):
        raise ValueError("Invalid MCP version mapping")
    return DemoClients(load_endpoints(json.dumps(selected["endpoints"])), timeout=10), versions


async def gather_demo_evidence(clients, version, candidate_sha256, query, consumer=True):
    """Fixed calls, no model-selected operations; independent endpoint failures stay visible."""
    result = MCPEvidence()

    def source(endpoint, operation, path, digest, text):
        identity = json.dumps([endpoint, operation, path, digest], separators=(",", ":"))
        result.sources.append(
            MCPSource(
                id="mcp_" + hashlib.sha256(identity.encode()).hexdigest(),
                endpoint=endpoint,
                operation=operation,
                source_ref=path,
                sha256=digest,
                text=text[:2000],
            )
        )
        if len(text) > 2000:
            result.evidence_gaps.append(f"mcp_{endpoint}_{operation}_excerpt_truncated")

    async def provider_reads():
        if version is None:
            result.evidence_gaps.append("mcp_provider_version_not_mapped")
            return
        spec = await clients.call("provider", "get_openapi_spec", {"version": version})
        if spec.status != "ok":
            result.evidence_gaps.append(f"mcp_provider_{spec.code}")
            return
        if spec.data.sha256 != candidate_sha256:
            result.evidence_gaps.append("mcp_provider_contract_mismatch")
            return
        source(
            "provider",
            "get_openapi_spec",
            spec.data.source_ref,
            spec.data.sha256,
            f"Provider contract {spec.data.version}; API version {spec.data.api_version}.",
        )
        changelog = await clients.call("provider", "get_changelog", {"version": version})
        if changelog.status == "ok":
            source(
                "provider",
                "get_changelog",
                changelog.data.source_ref,
                changelog.data.sha256,
                changelog.data.content,
            )
        else:
            result.evidence_gaps.append(f"mcp_provider_changelog_{changelog.code}")

    async def consumer_reads():
        if not consumer:
            return
        response = await clients.call(
            "consumer",
            "search_code",
            {
                "repository": "consumer",
                "query": query,
                "limit": 5,
            },
        )
        if response.status != "ok":
            result.evidence_gaps.append(f"mcp_consumer_{response.code}")
            return
        result.code = SearchResult.model_validate(response.data.model_dump())
        if not result.code.hits:
            result.evidence_gaps.append("mcp_consumer_no_exact_matches")
            return
        hits = result.code.hits
        if len({h.id for h in hits}) != len(hits) or any(query not in h.snippet for h in hits):
            result.code = None
            result.evidence_gaps.append("mcp_consumer_search_mismatch")
            return
        if (
            result.code.truncated
            or result.code.skipped_entries
            or any(h.snippet_truncated for h in result.code.hits)
        ):
            result.evidence_gaps.append("mcp_consumer_search_incomplete")
        hit = result.code.hits[0]
        file = await clients.call(
            "consumer",
            "get_file",
            {
                "repository": "consumer",
                "path": hit.path,
                "start_line": hit.line,
                "end_line": hit.line + 19,
            },
        )
        if file.status != "ok":
            result.evidence_gaps.append(f"mcp_consumer_file_{file.code}")
        elif file.data.file_sha256 != hit.file_sha256:
            result.evidence_gaps.append("mcp_consumer_file_changed")
        elif not file.data.lines or not file.data.lines[0].text.startswith(
            hit.snippet, hit.snippet_start_column - 1
        ):
            # The hash is supplied by the same peer. Check its two observations agree.
            result.code = None
            result.evidence_gaps.append("mcp_consumer_search_mismatch")
        else:
            text = "\n".join(f"{line.line}: {line.text}" for line in file.data.lines)
            source("consumer", "get_file", f"{hit.path}:{hit.line}", file.data.file_sha256, text)
            if file.data.truncated or len(result.code.hits) > 1:
                result.evidence_gaps.append("mcp_consumer_file_context_limited")

    await asyncio.gather(provider_reads(), consumer_reads())
    result.sources.sort(key=lambda item: item.id)
    result.evidence_gaps = sorted(set(result.evidence_gaps))
    return result
