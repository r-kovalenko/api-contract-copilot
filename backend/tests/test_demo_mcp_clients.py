import asyncio
import hashlib
import json
import sys
from pathlib import Path

import pytest
from mcp import types

from app.demo_mcp_clients import DemoClients, DemoEndpoint, load_endpoints, validate_result
from app.demo_mcp_schemas import OPERATIONS


def test_smoke_rejects_duplicate_endpoint_before_launch(monkeypatch, capsys):
    from app.demo_mcp_smoke import run

    raw = '{"consumer":{"python":"private-path"},"consumer":{}}'
    monkeypatch.setenv("DEMO_MCP_ENDPOINTS", raw)
    with pytest.raises(ValueError, match="^Invalid MCP configuration$"):
        load_endpoints(raw)
    assert asyncio.run(run()) == 1
    assert capsys.readouterr().out.strip() == "Invalid DEMO_MCP_ENDPOINTS configuration"


# A synthetic JSON-RPC peer, deliberately independent of the client SDK.
PEER = """
import json, os, sys, time
from pathlib import Path
mode = MODE
Path("pid").write_text(str(os.getpid()))
if mode == "hang":
    time.sleep(60)
for line in sys.stdin:
    request = json.loads(line)
    if "id" not in request:
        continue
    method = request["method"]
    if method == "initialize":
        result = {"protocolVersion":"2025-11-25", "capabilities":{"tools":{}},
                  "serverInfo":{"name":"synthetic", "version":"1"}}
    elif method == "tools/list":
        names = ["get_openapi_spec", "get_api_version", "get_changelog"]
        if mode == "tools":
            names.append("execute_shell")
        result = {"tools":[{"name":n,"inputSchema":{"type":"object"}} for n in names]}
    else:
        if mode == "oversize":
            sys.stdout.write("x" * (2 * 1024 * 1024) + "\\n")
            sys.stdout.flush()
            continue
        if mode == "utf8":
            sys.stdout.buffer.write(b"\\xff\\n")
            sys.stdout.buffer.flush()
            continue
        if mode == "disconnect":
            break
        data = {"version":"v1", "api_version":"1.0.0",
                "source_ref":"contracts/v1.json", "sha256":"a"*64}
        if mode == "wrong_version":
            data["version"] = "v2"
        envelope = {"data": data}
        if mode == "error":
            envelope = {"error":{"code":"SECRET_SHOULD_NOT_ESCAPE"}}
        result = {"content":[{"type":"text","text":json.dumps(envelope)}],
                  "structuredContent": envelope, "isError": mode == "error"}
        if mode == "malformed":
            result["structuredContent"] = {"data": {}}
    print(json.dumps({"jsonrpc":"2.0","id":request["id"],"result":result}), flush=True)
"""


@pytest.fixture
def endpoint(tmp_path):
    def make(mode="ok"):
        app = tmp_path / "app"
        app.mkdir(exist_ok=True)
        (app / "__init__.py").write_text("")
        (app / "mcp_server.py").write_text(PEER.replace("MODE", repr(mode)))
        return DemoEndpoint(Path(sys.executable), tmp_path)

    return make


def test_success_and_cleanup(endpoint):
    demo = endpoint()
    clients = DemoClients({"provider": demo})
    result = asyncio.run(clients.call("provider", "get_api_version", {"version": "v1"}))
    assert result.status == "ok"
    assert result.data.version == "v1"
    assert not clients._busy


@pytest.mark.parametrize(
    "mode,code",
    [
        ("tools", "unexpected_tools"),
        ("oversize", "response_too_large"),
        ("utf8", "invalid_response"),
        ("disconnect", "connection_failed"),
        ("malformed", "invalid_response"),
        ("wrong_version", "invalid_response"),
        ("error", "server_error"),
    ],
)
def test_untrusted_peer(endpoint, mode, code):
    clients = DemoClients({"provider": endpoint(mode)})
    result = asyncio.run(clients.call("provider", "get_api_version", {"version": "v1"}))
    assert result.status == "unavailable"
    assert result.code == code
    assert result.data is None
    assert "SECRET" not in repr(result)


def test_timeout_and_next_call(endpoint):
    demo = endpoint("hang")
    clients = DemoClients({"provider": demo}, timeout=0.5)
    result = asyncio.run(clients.call("provider", "get_api_version", {"version": "v1"}))
    assert result.status == "unavailable"
    assert result.code == "timeout"
    assert not clients._busy


@pytest.mark.parametrize(
    "name,operation,args",
    [
        ("http://169.254.169.254", "get_api_version", {}),
        ("provider", "execute_shell", {}),
        ("provider", "get_api_version", {"version": "v3"}),
        ("consumer", "get_file", {"repository": "consumer", "path": "../.env"}),
        ("consumer", "get_file", {"repository": "consumer", "path": "app/a.py", "end_line": 201}),
        ("consumer", "search_code", {"repository": "other", "query": "token"}),
    ],
)
def test_reject_before_launch(endpoint, name, operation, args):
    demo = endpoint()
    result = asyncio.run(DemoClients({"provider": demo}).call(name, operation, args))
    assert result.status == "rejected"
    assert not (demo.checkout / "pid").exists()


@pytest.mark.parametrize(
    "raw",
    [
        '{"remote":{}}',
        '{"provider":{"url":"http://localhost"}}',
        '{"provider":{"python":"https://example.com/python","checkout":"/tmp"}}',
        '{"provider":{"python":"python","checkout":"relative"}}',
    ],
)
def test_no_network_or_implicit_configuration(raw):
    with pytest.raises(ValueError):
        load_endpoints(raw)


def test_unconfigured_is_explicit():
    assert load_endpoints("") == {}
    result = asyncio.run(DemoClients({}).call("provider", "get_api_version", {"version": "v1"}))
    assert result.code == "not_configured"


def test_operator_config_roundtrip(endpoint):
    demo = endpoint()
    raw = json.dumps({"provider": {"python": str(demo.python), "checkout": str(demo.checkout)}})
    assert load_endpoints(raw) == {"provider": demo}


def test_cancellation_and_concurrency_reap_process(endpoint, monkeypatch):
    demo = endpoint("hang")
    processes = []
    original = asyncio.create_subprocess_exec

    async def spawn(*args, **kwargs):
        assert "SYNTHETIC_API_KEY" not in kwargs["env"]
        assert "PYTHONPATH" not in kwargs["env"]
        assert args[1:] == ("-s", "-m", "app.mcp_server")
        process = await original(*args, **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setenv("SYNTHETIC_API_KEY", "synthetic-test-value")
    monkeypatch.setenv("PYTHONPATH", "untrusted")

    async def run():
        clients = DemoClients({"provider": demo})
        task = asyncio.create_task(clients.call("provider", "get_api_version", {"version": "v1"}))
        async with asyncio.timeout(10):
            while not processes:
                await asyncio.sleep(0.01)
        result = await clients.call("provider", "get_api_version", {"version": "v1"})
        assert result.code == "busy"
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert processes[0].returncode is not None
        assert not clients._busy

    asyncio.run(run())


def test_server_removed_after_configuration(endpoint):
    demo = endpoint()
    (demo.checkout / "app" / "mcp_server.py").unlink()
    result = asyncio.run(
        DemoClients({"provider": demo}).call("provider", "get_api_version", {"version": "v1"})
    )
    assert result.status == "unavailable"
    assert result.code == "connection_failed"


def response(data):
    envelope = {"data": data}
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(envelope))],
        structured_content=envelope,
    )


@pytest.mark.parametrize(
    "endpoint,operation,args,data",
    [
        (
            "provider",
            "get_openapi_spec",
            {"version": "v1"},
            {
                "version": "v1",
                "api_version": "1.0.0",
                "source_ref": "contracts/v1.json",
                "sha256": hashlib.sha256(b"{}").hexdigest(),
                "specification": {},
            },
        ),
        (
            "provider",
            "get_changelog",
            {"version": "v1"},
            {
                "version": "v1",
                "api_version": "1.0.0",
                "source_ref": "docs/changelog.md",
                "sha256": hashlib.sha256(b"## 1.0.0").hexdigest(),
                "heading": "## 1.0.0",
                "content": "## 1.0.0",
            },
        ),
        (
            "consumer",
            "search_code",
            {"repository": "consumer", "query": "customer"},
            {
                "repository": "consumer",
                "query": "customer",
                "scope": "",
                "hits": [],
                "truncated": False,
                "searched_files": 1,
                "skipped_entries": 0,
            },
        ),
        (
            "consumer",
            "get_file",
            {"repository": "consumer", "path": "app/client.py"},
            {
                "repository": "consumer",
                "path": "app/client.py",
                "file_sha256": "a" * 64,
                "total_lines": 1,
                "lines": [{"line": 1, "text": "synthetic"}],
                "truncated": False,
            },
        ),
        (
            "consumer",
            "list_dependencies",
            {"repository": "consumer"},
            {
                "repository": "consumer",
                "group": "runtime",
                "declared": ["example==1.0"],
                "locked": [{"name": "example", "version": "1.0", "marker": None}],
                "sources": [
                    {"path": "pyproject.toml", "sha256": "a" * 64},
                    {"path": "requirements-runtime.txt", "sha256": "b" * 64},
                ],
            },
        ),
    ],
)
def test_typed_payloads_and_request_binding(endpoint, operation, args, data):
    request_type, result_type = OPERATIONS[endpoint][operation]
    request = request_type.model_validate(args)
    result = validate_result(endpoint, operation, request, response(data))
    assert result.status == "ok"
    assert isinstance(result.data, result_type)
    key = {
        "get_openapi_spec": "sha256",
        "get_changelog": "sha256",
        "search_code": "query",
        "get_file": "path",
        "list_dependencies": "group",
    }[operation]
    wrong = dict(data)
    wrong[key] = "b" * 64 if key == "sha256" else "wrong"
    with pytest.raises(ValueError):
        validate_result(endpoint, operation, request, response(wrong))


def test_consumer_output_cap_precedes_parsing():
    result = response({"payload": "x" * (256 * 1024)})
    assert validate_result("consumer", "get_file", None, result).code == "response_too_large"
