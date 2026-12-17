import json

import httpx
import pytest
from opentelemetry.sdk.trace.export import SpanExportResult

from app.local_tracing import URL, LocalExporter
from app.telemetry import span


@pytest.mark.parametrize(
    "body,success",
    [
        (b"{}", True),
        (b'{"partialSuccess":{"rejectedSpans":"0","errorMessage":"private-warning"}}', True),
        (b'{"partialSuccess":{"rejectedSpans":"1","errorMessage":"private-error"}}', False),
        (b'{"partialSuccess":{"rejectedSpans":2}}', False),
        (b'{"partialSuccess":{"rejectedSpans":false}}', False),
        (b'{"partialSuccess":[]}', False),
        (b"private-invalid", False),
        (b" " * 16384 + b"{}", False),
    ],
)
def test_collector_acknowledgement(monkeypatch, capsys, body, success):
    def send(self, request, **kwargs):
        assert request.headers["accept-encoding"] == "identity"
        return httpx.Response(200, content=body)

    monkeypatch.setattr(httpx.Client, "send", send)
    with span("test.local") as record:
        pass
    result = LocalExporter().export([record])
    assert result == (SpanExportResult.SUCCESS if success else SpanExportResult.FAILURE)
    logs = capsys.readouterr().err
    assert "private-" not in logs
    assert ("trace_export_failed" in logs) == (not success)


def test_local_export_and_failure_are_content_free(monkeypatch, capsys):
    requests = []

    def handle(request):
        requests.append(request)
        raise httpx.ConnectError("private-error")

    def send(self, request, **kwargs):
        return handle(request)

    monkeypatch.setattr(httpx.Client, "send", send)
    with span("test.local") as record:
        record.set_attribute("outcome", "failed")
    assert LocalExporter().export([record]) == SpanExportResult.FAILURE
    assert str(requests[0].url) == URL
    logs = capsys.readouterr().err
    assert "private-error" not in logs
    assert json.loads(logs.splitlines()[0])["trace_id"] == f"{record.context.trace_id:032x}"
    assert "trace_export_failed" in logs
