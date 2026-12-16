import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.responses import Response
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from app import telemetry
from app.code_search import RepositorySearch
from app.demo_mcp_clients import DemoClients
from app.evidence_agent import summarize_evidence
from app.main import app
from app.model_provider import FakeProvider, GenerationRequest, generate_evidence, parse_response
from app.tool_registry import ToolRegistry


@pytest.fixture
def spans(monkeypatch):
    exporter = InMemorySpanExporter()
    provider = TracerProvider(resource=telemetry.provider.resource, shutdown_on_exit=False)
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(telemetry, "tracer", provider.get_tracer("test"))
    yield exporter
    provider.shutdown()


def test_http_propagation_and_sensitive_headers_are_not_recorded(spans):
    incoming = "a" * 32
    with TestClient(app) as client:
        response = client.get(
            "/api/health?secret=private-query",
            headers={
                "traceparent": f"00-{incoming}-{'b' * 16}-01",
                "authorization": "Bearer private-token",
                "baggage": "private-baggage",
                "tracestate": "private-state",
            },
        )
        assert response.headers["x-trace-id"] == incoming
        invalid = client.get("/api/health", headers={"traceparent": "invalid-private-header"})
        assert len(invalid.headers["x-trace-id"]) == 32
        assert invalid.headers["x-trace-id"] != incoming
    records = spans.get_finished_spans()
    assert records[0].parent.span_id == int("b" * 16, 16)
    assert all(s.end_time >= s.start_time for s in records)
    assert "private" not in "".join(s.to_json() for s in records)


@pytest.mark.parametrize("status,outcome", [(200, "ok"), (404, "rejected"), (503, "failed")])
def test_http_span_outcome_and_ambiguous_parent(spans, status, outcome):
    incoming = "a" * 32
    headers = [("traceparent", f"00-{incoming}-{'b' * 16}-01"), ("traceparent", "private")]
    handler = telemetry.TraceRequests(Response("private-body", status_code=status))
    response = TestClient(handler).get("/", headers=headers)
    (record,) = spans.get_finished_spans()
    assert record.parent is None
    assert response.headers["x-trace-id"] == f"{record.context.trace_id:032x}" != incoming
    assert record.attributes["outcome"] == outcome
    assert record.attributes["http.status_code"] == status
    assert record.status.status_code == (StatusCode.ERROR if status >= 500 else StatusCode.UNSET)
    assert "private" not in record.to_json()


def test_agent_tool_model_and_mcp_share_context_without_content(spans):
    async def run():
        with telemetry.span("test.root"):
            root = telemetry.trace_id()
            registry = ToolRegistry(RepositorySearch({}))
            response = registry.invoke(
                {"operation": "search_code", "repository": "missing", "query": "private-query"}
            )
            summarize_evidence([response])
            await generate_evidence(
                FakeProvider(), GenerationRequest(question="private-prompt", evidence=[])
            )
            await DemoClients({}).call("provider", "get_api_version", {"version": "v1"})
            return root

    root = asyncio.run(run())
    records = spans.get_finished_spans()
    expected = {
        "test.root",
        "tool.dispatch",
        "retrieval.code",
        "agent.evidence",
        "model.generate",
        "model.fake",
        "mcp.client",
    }
    assert {s.name for s in records} == expected
    assert all(f"{s.context.trace_id:032x}" == root and s.context.span_id for s in records)
    assert all(s.parent is not None for s in records if s.name != "test.root")
    assert "private" not in "".join(s.to_json() for s in records)


def test_exception_payload_and_stack_are_never_exported(spans):
    @telemetry.traced("test.failure")
    def fail():
        raise ValueError("private-token-and-source-text")

    with pytest.raises(ValueError):
        fail()
    record = spans.get_finished_spans()[0]
    assert record.status.status_code == StatusCode.ERROR
    assert not record.events
    assert record.status.description is None
    assert "private" not in record.to_json()


def test_usage_and_retrieval_metadata_are_bounded(spans):
    with telemetry.span("test.metadata"):
        parse_response(
            json.dumps(
                {
                    "status": "completed",
                    "usage": {"input_tokens": 12, "output_tokens": 4},
                    "output": [
                        {
                            "type": "message",
                            "role": "assistant",
                            "content": [
                                {
                                    "type": "output_text",
                                    "text": '{"claims":[],"evidence_gaps":["missing"]}',
                                }
                            ],
                        }
                    ],
                }
            ).encode(),
            GenerationRequest(question="private", evidence=[]),
        )
        telemetry.metric("private-key", 1)
        telemetry.metric("model.attempt", "private-text")
        telemetry.describe(
            SimpleNamespace(
                hits=[SimpleNamespace(source_id="a" * 64), SimpleNamespace(source_id="private-id")]
            )
        )
    attrs = spans.get_finished_spans()[0].attributes
    assert attrs["tokens.input"] == 12 and attrs["tokens.output"] == 4
    assert attrs["retrieval.ids"] == ("a" * 64,)
    assert "private" not in str(dict(attrs))


def test_concurrent_contexts_do_not_leak(spans):
    async def one():
        with telemetry.span("test.concurrent"):
            before = telemetry.trace_id()
            await asyncio.sleep(0)
            assert telemetry.trace_id() == before
            return before

    async def run():
        return await asyncio.gather(one(), one())

    first, second = asyncio.run(run())
    assert first != second
    assert telemetry.trace_id() is None
