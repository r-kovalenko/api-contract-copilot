"""Exercise the built nginx image against an isolated synthetic localhost upstream."""

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from http.client import HTTPConnection

UPSTREAM = """
from http.server import BaseHTTPRequestHandler, HTTPServer
import json, time
class Handler(BaseHTTPRequestHandler):
    readiness = iter((200, 503, 200))

    def do_POST(self):
        origins = self.headers.get_all("Origin", [])
        expected = b'{"name":"Proxy demo"}'
        if (self.path != "/api/projects"
            or self.headers.get("Content-Type") != "application/json"
            or self.headers.get("Content-Length") != str(len(expected))
            or self.rfile.read(len(expected)) != expected):
            self.send_error(400)
            return
        allowed = origins == ["https://staging.example.com"]
        self.send_response(201 if allowed else 403)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"origins": origins}).encode())

    def do_GET(self):
        if self.path in ('/api/health', '/api/ready'):
            live = self.path == '/api/health'
            status = 200 if live else next(self.readiness)
            body = {'status': 'ok' if live else 'ready', 'service': 'api-contract-copilot'}
            if status == 503:
                body = {'detail': 'Database is not ready'}
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())
            return
        self.send_response(200)
        kind = 'text/event-stream' if self.path.endswith('/stream') else 'application/json'
        self.send_header('Content-Type', kind)
        self.end_headers()
        if self.path.endswith('/stream'):
            self.wfile.write(b'data: first\\n\\n'); self.wfile.flush()
            time.sleep(5)
            self.wfile.write(b'data: last\\n\\n'); self.wfile.flush()
        else:
            body = {'path': self.path, 'origin': self.headers.get('Origin')}
            self.wfile.write(json.dumps(body).encode())
    def log_message(self, *args): pass
HTTPServer(('127.0.0.1', 8000), Handler).serve_forever()
"""


def docker(*args, check=True):
    return subprocess.run(
        ["docker", *args], check=check, capture_output=True, text=True, timeout=180
    )


def check_security_headers(response):
    expected = {
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        "Content-Security-Policy": (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
        ),
    }
    for name, value in expected.items():
        if response.headers.get_all(name) != [value]:
            raise AssertionError(
                f"Missing, duplicate or changed {name} on HTTP {response.status}"
            )


def check_health_routes(port):
    # A load balancer sees the first response, without following redirects.
    for expected in (200, 503, 200):
        for path, status, state in (
            ("/api/ready", expected, "ready"),
            ("/api/health", 200, "ok"),
        ):
            connection = HTTPConnection("127.0.0.1", int(port), timeout=5)
            try:
                connection.request("GET", path)
                response = connection.getresponse()
                check_security_headers(response)
                body = (
                    {"status": state, "service": "api-contract-copilot"}
                    if status == 200
                    else {"detail": "Database is not ready"}
                )
                if (
                    response.status != status
                    or response.headers.get_content_type() != "application/json"
                    or json.loads(response.read(4096)) != body
                ):
                    raise AssertionError(f"Unexpected proxy response for {path}")
            finally:
                connection.close()
        print(f"Staging proxy readiness {expected}, liveness 200")


def check_write_routes(port):
    trusted = "https://staging.example.com"
    body = b'{"name":"Proxy demo"}'
    for origins, status in (
        ([trusted], 201),
        ([], 403),
        (["null"], 403),
        (["https://other.example.com"], 403),
        ([trusted, trusted], 403),
    ):
        connection = HTTPConnection("127.0.0.1", int(port), timeout=5)
        try:
            connection.putrequest("POST", "/api/projects")
            connection.putheader("Content-Type", "application/json")
            connection.putheader("Content-Length", str(len(body)))
            for origin in origins:
                connection.putheader("Origin", origin)
            connection.endheaders(body)
            response = connection.getresponse()
            check_security_headers(response)
            if (
                response.status != status
                or response.headers.get_content_type() != "application/json"
                or json.loads(response.read(4096)) != {"origins": origins}
            ):
                raise AssertionError("Proxy changed write headers, body or response")
        finally:
            connection.close()
    print("Staging proxy preserved JSON writes and upstream Origin decisions")


def smoke(image):
    suffix = uuid.uuid4().hex[:12]
    upstream, frontend = f"copilot-upstream-{suffix}", f"copilot-proxy-{suffix}"
    # Ignore host HTTP proxy settings: probes target only this local synthetic service.
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        docker(
            "run",
            "-d",
            "--name",
            upstream,
            "-p",
            "127.0.0.1::8080",
            "python:3.12-slim",
            "python",
            "-u",
            "-c",
            UPSTREAM,
        )
        port = docker("port", upstream, "8080/tcp").stdout.strip().split(":")[-1]
        if not port.isdigit():
            raise RuntimeError("Unexpected Docker port mapping")
        base = f"http://127.0.0.1:{port}"
        docker(
            "run",
            "-d",
            "--name",
            frontend,
            "--network",
            f"container:{upstream}",
            "-e",
            "COPILOT_PROXY_MODE=staging",
            image,
        )
        request = urllib.request.Request(
            base + "/api/probe", headers={"Origin": "https://staging.example.com"}
        )
        for attempt in range(30):
            try:
                with client.open(base + "/", timeout=2) as response:
                    assert response.status == 200
                    check_security_headers(response)
                # The static homepage can be ready before the upstream process.
                with client.open(request, timeout=2) as response:
                    assert response.status == 200
                    check_security_headers(response)
                break
            except (OSError, urllib.error.URLError):
                if attempt == 29:
                    raise
                time.sleep(1)
        with client.open(request, timeout=5) as response:
            assert json.load(response) == {
                "path": "/api/probe",
                "origin": "https://staging.example.com",
            }
            check_security_headers(response)
        check_health_routes(port)
        check_write_routes(port)
        request = urllib.request.Request(
            base + "/api/probe", data=b"x" * (1024 * 1024 + 1)
        )
        try:
            client.open(request, timeout=5)
            raise AssertionError("Oversized request was accepted")
        except urllib.error.HTTPError as error:
            assert error.code == 413
            check_security_headers(error)
        started = time.monotonic()
        with client.open(base + "/api/stream", timeout=10) as response:
            check_security_headers(response)
            assert response.readline() == b"data: first\n"
            assert time.monotonic() - started < 4, "SSE first event was buffered"
            assert b"data: last" in response.read()
        invalid = docker(
            "run", "--rm", "-e", "COPILOT_PROXY_MODE=untrusted", image, check=False
        )
        assert invalid.returncode != 0
        assert "COPILOT_PROXY_MODE must be" in invalid.stderr
        print(
            "Staging proxy: security headers, upstream, Origin, body limit, SSE and invalid-mode checks passed"
        )
    except Exception:
        for container in (upstream, frontend):
            logs = docker("logs", container, check=False)
            print(f"{container}:\n{logs.stdout}\n{logs.stderr}", file=sys.stderr)
        raise
    finally:
        docker("rm", "-f", frontend, upstream, check=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    smoke(parser.parse_args().image)
