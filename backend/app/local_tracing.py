"""Bounded local OTLP/HTTP JSON export and correlated diagnostic output."""

import json
import sys

import httpx
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult

URL = "http://collector:4318/v1/traces"
MAX_RESPONSE = 16 * 1024


def accepted(response: httpx.Response) -> bool:
    """A successful HTTP response may still report dropped spans."""
    if response.status_code != 200:
        return False
    body = bytearray()
    for chunk in response.iter_bytes(chunk_size=4096):
        if len(body) + len(chunk) > MAX_RESPONSE:
            return False
        body.extend(chunk)
    try:
        result = json.loads(body)
    except (ValueError, RecursionError):
        return False
    if not isinstance(result, dict):
        return False
    partial = result.get("partialSuccess", {})
    if not isinstance(partial, dict):
        return False
    rejected = partial.get("rejectedSpans", 0)
    return (type(rejected) is int and rejected == 0) or rejected == "0"


def scalar(value):
    if isinstance(value, tuple):
        return {"arrayValue": {"values": [scalar(item) for item in value]}}
    if isinstance(value, int):
        return {"intValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    return {"stringValue": value}


def encode(record):
    item = {
        "traceId": f"{record.context.trace_id:032x}",
        "spanId": f"{record.context.span_id:016x}",
        "name": record.name,
        "kind": 1,
        "startTimeUnixNano": str(record.start_time),
        "endTimeUnixNano": str(record.end_time),
        "status": {"code": record.status.status_code.value},
        "attributes": [{"key": k, "value": scalar(v)} for k, v in record.attributes.items()],
    }
    if record.parent:
        item["parentSpanId"] = f"{record.parent.span_id:016x}"
    return item


class LocalExporter(SpanExporter):
    def export(self, spans):
        records = [encode(s) for s in spans]
        for s, item in zip(spans, records, strict=True):
            print(
                json.dumps(
                    {
                        "trace_id": item["traceId"],
                        "span_id": item["spanId"],
                        "span": s.name,
                        "outcome": s.attributes.get("outcome"),
                        "duration_ms": round((s.end_time - s.start_time) / 1e6, 2),
                    }
                ),
                file=sys.stderr,
            )
        payload = {
            "resourceSpans": [
                {
                    "resource": {
                        "attributes": [
                            {"key": "service.name", "value": scalar("api-contract-copilot")}
                        ]
                    },
                    "scopeSpans": [{"scope": {"name": "copilot.explicit"}, "spans": records}],
                }
            ]
        }
        try:
            with httpx.Client(
                timeout=2,
                trust_env=False,
                follow_redirects=False,
                headers={"Accept-Encoding": "identity"},
            ) as client:
                with client.stream("POST", URL, json=payload) as response:
                    if accepted(response):
                        return SpanExportResult.SUCCESS
        except httpx.HTTPError:
            pass
        print('{"event":"trace_export_failed"}', file=sys.stderr)
        return SpanExportResult.FAILURE


def enable(provider):
    provider.add_span_processor(
        BatchSpanProcessor(
            LocalExporter(),
            max_queue_size=512,
            max_export_batch_size=64,
            schedule_delay_millis=500,
        )
    )
