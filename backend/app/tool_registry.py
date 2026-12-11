"""Application-owned, read-only tool dispatch; payloads never select implementations."""

import asyncio
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from app.code_search import RepositorySearch, SearchError, SearchRequest, SearchResult
from app.knowledge import KnowledgeError, KnowledgeSearch
from app.knowledge_schemas import KnowledgeRequest, KnowledgeResult
from app.mcp_evidence import MCPEvidence, gather_demo_evidence
from app.telemetry import traced


class SearchCodeCall(SearchRequest):
    operation: Literal["search_code"]


class SearchKnowledgeCall(KnowledgeRequest):
    operation: Literal["search_knowledge"]
    limit: int = Field(default=5, ge=1, le=20, strict=True)


class DemoEvidenceCall(SearchRequest):
    operation: Literal["gather_demo_evidence"]
    repository: Literal["consumer"] = "consumer"
    version: Literal["v1", "v2"]
    candidate_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    limit: Literal[5] = 5
    scope: Literal[""] = ""


call_adapter = TypeAdapter(
    Annotated[
        SearchCodeCall | SearchKnowledgeCall | DemoEvidenceCall, Field(discriminator="operation")
    ]
)


class DemoEvidenceResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    status: Literal["ok"] = "ok"
    operation: Literal["gather_demo_evidence"] = "gather_demo_evidence"
    result: MCPEvidence


class KnowledgeEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    status: Literal["ok"] = "ok"
    operation: Literal["search_knowledge"] = "search_knowledge"
    result: KnowledgeResult


class ToolEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    status: Literal["ok"] = "ok"
    operation: Literal["search_code"] = "search_code"
    result: SearchResult


class ToolRejected(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    status: Literal["rejected"] = "rejected"
    code: Literal["invalid_request", "unknown_repository", "unsafe_scope", "unknown_project"]


class ToolUnavailable(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    status: Literal["unavailable"] = "unavailable"
    code: Literal[
        "invalid_repository",
        "repository_unavailable",
        "repository_changed",
        "corpus_limit",
        "busy",
        "timeout",
        "engine_unavailable",
        "engine_failed",
        "output_limit",
        "invalid_output",
        "knowledge_unavailable",
        "mcp_not_configured",
    ]


ToolResponse = Annotated[
    Annotated[
        ToolEvidence | KnowledgeEvidence | DemoEvidenceResult, Field(discriminator="operation")
    ]
    | ToolRejected
    | ToolUnavailable,
    Field(discriminator="status"),
]
response_adapter = TypeAdapter(ToolResponse)


class ToolRegistry:
    """Construct per authorized repository set; never share broader access by default."""

    def __init__(
        self, search: RepositorySearch, knowledge: KnowledgeSearch | None = None, mcp_config=None
    ):
        self._search = search
        self._knowledge = knowledge
        self._mcp_config = mcp_config

    @traced("tool.dispatch")
    def invoke(self, payload: object) -> ToolResponse:
        try:
            call = call_adapter.validate_python(payload)
        except ValidationError:
            # Do not echo raw validation inputs, paths, or model-provided instructions.
            return ToolRejected(code="invalid_request")
        if isinstance(call, DemoEvidenceCall):
            if self._mcp_config is None or call.version not in self._mcp_config[1].values():
                return ToolUnavailable(code="mcp_not_configured")
            return DemoEvidenceResult(
                result=asyncio.run(
                    gather_demo_evidence(
                        self._mcp_config[0],
                        call.version,
                        call.candidate_sha256,
                        call.query,
                    )
                )
            )
        if isinstance(call, SearchKnowledgeCall):
            if self._knowledge is None:
                return ToolUnavailable(code="knowledge_unavailable")
            try:
                return KnowledgeEvidence(
                    result=self._knowledge.search(
                        KnowledgeRequest.model_validate(call.model_dump(exclude={"operation"}))
                    )
                )
            except KnowledgeError as error:
                return response_adapter.validate_python(
                    {
                        "status": "rejected" if error.code == "unknown_project" else "unavailable",
                        "code": error.code,
                    }
                )
        request = SearchRequest.model_validate(call.model_dump(exclude={"operation"}))
        try:
            return ToolEvidence(result=self._search.search(request))
        except SearchError as error:
            status = (
                "rejected"
                if error.code in {"unknown_repository", "unsafe_scope"}
                else "unavailable"
            )
            # Only known safe codes cross the boundary. Unexpected failures propagate
            # to the host, never masquerading as successful or missing evidence.
            return response_adapter.validate_python({"status": status, "code": error.code})
