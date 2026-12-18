"""Explicit content-free tracing with optional local export."""

import inspect
import os
import re
from contextlib import contextmanager
from functools import wraps

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import SpanLimits, TracerProvider
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
from opentelemetry.trace import Status, StatusCode
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

local = os.getenv("COPILOT_LOCAL_TRACING") == "1"
provider = TracerProvider(
    resource=Resource({"service.name": "api-contract-copilot"}),
    sampler=ALWAYS_ON,
    span_limits=SpanLimits(max_attributes=16, max_events=0, max_links=1, max_attribute_length=128),
    shutdown_on_exit=local,
)
if local:
    from app.local_tracing import enable

    enable(provider)
tracer = provider.get_tracer("copilot.explicit")
_ids = re.compile(
    r"(?:[0-9a-f]{32}|[0-9a-f]{64}|mcp_[0-9a-f]{64}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})"
)


def trace_id() -> str | None:
    context = trace.get_current_span().get_span_context()
    return f"{context.trace_id:032x}" if context.is_valid else None


def origin_trace(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9a-f]{32}", value):
        trace.get_current_span().set_attribute("workflow.origin_trace_id", value)


def metric(name: str, value: int | float):
    if (
        name in {"tokens.input", "tokens.output", "model.attempt", "approval.wait_ms"}
        and type(value) in (int, float)
        and 0 <= value <= 10**12
    ):
        trace.get_current_span().set_attribute(name, value)


def operation(value):
    if value in {
        "search_code",
        "search_knowledge",
        "gather_demo_evidence",
        "get_openapi_spec",
        "get_api_version",
        "get_changelog",
        "get_file",
        "list_dependencies",
        "get_contract",
        "list_contract_versions",
        "compare_contracts",
        "search_api_docs",
        "get_change_details",
    }:
        trace.get_current_span().set_attribute("operation", value)


def describe(result):
    """Capture only known enums, counts and opaque evidence identifiers."""
    span = trace.get_current_span()
    operation(getattr(result, "operation", None))
    if getattr(result, "is_error", False) is True:
        span.set_attribute("outcome", "unavailable")
        span.set_status(Status(StatusCode.ERROR))
    status = getattr(result, "status", None)
    if status in {"ok", "rejected", "unavailable", "partial", "evidence_ready"}:
        span.set_attribute("outcome", status)
        if status in {"rejected", "unavailable"}:
            span.set_status(Status(StatusCode.ERROR))
    evidence = getattr(result, "result", getattr(result, "report", result))
    gaps = getattr(evidence, "evidence_gaps", None)
    if isinstance(gaps, list):
        span.set_attribute("evidence.gap_count", min(len(gaps), 1000))
        if gaps:
            span.set_attribute("outcome", "partial")
    hits = getattr(evidence, "hits", None)
    if isinstance(hits, list):
        span.set_attribute("retrieval.count", len(hits))
        ids = [str(getattr(h, "source_id", getattr(h, "id", ""))) for h in hits[:20]]
        span.set_attribute("retrieval.ids", tuple(value for value in ids if _ids.fullmatch(value)))


@contextmanager
def span(name: str, *, context=None):
    with tracer.start_as_current_span(
        name, context=context, record_exception=False, set_status_on_exception=False
    ) as current:
        current.set_attribute("outcome", "ok")
        try:
            yield current
        except BaseException:
            # Exception messages, stack traces and validation inputs can contain secrets.
            current.set_attribute("outcome", "failed")
            current.set_status(Status(StatusCode.ERROR))
            raise


def traced(name: str):
    """Names are source-code constants; arguments/results are never serialized."""

    def decorate(function):
        if inspect.iscoroutinefunction(function):

            @wraps(function)
            async def asynchronous(*args, **kwargs):
                with span(name):
                    result = await function(*args, **kwargs)
                    describe(result)
                    return result

            return asynchronous

        @wraps(function)
        def synchronous(*args, **kwargs):
            with span(name):
                result = function(*args, **kwargs)
                describe(result)
                return result

        return synchronous

    return decorate


class TraceRequests:
    """Pure ASGI middleware keeps streaming/thread-pool work in the request context."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        # Accept only the fixed W3C traceparent shape. Ignore baggage and tracestate.
        values = [v for k, v in scope.get("headers", []) if k.lower() == b"traceparent"]
        parent = ""
        if len(values) == 1 and re.fullmatch(rb"00-[0-9a-f]{32}-[0-9a-f]{16}-0[01]", values[0]):
            parent = values[0].decode("ascii")
        context = TraceContextTextMapPropagator().extract({"traceparent": parent})
        with span("http.request", context=context) as current:

            async def traced_send(message):
                if message["type"] == "http.response.start":
                    current.set_attribute("http.status_code", message["status"])
                    if message["status"] >= 500:
                        current.set_attribute("outcome", "failed")
                        current.set_status(Status(StatusCode.ERROR))
                    elif message["status"] >= 400:
                        current.set_attribute("outcome", "rejected")
                    message = dict(message)
                    message["headers"] = list(message.get("headers", [])) + [
                        (b"x-trace-id", trace_id().encode())
                    ]
                await send(message)

            await self.app(scope, receive, traced_send)
