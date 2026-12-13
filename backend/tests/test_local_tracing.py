import json

import httpx
from opentelemetry.sdk.trace.export import SpanExportResult

from app.local_tracing import URL, LocalExporter
from app.telemetry import span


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
