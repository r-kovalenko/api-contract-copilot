"""Exercise the built nginx image against an isolated synthetic localhost upstream."""

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

UPSTREAM = """
from http.server import BaseHTTPRequestHandler, HTTPServer
import json, time
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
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
                # The static homepage can be ready before the upstream process.
                with client.open(request, timeout=2) as response:
                    assert response.status == 200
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
            assert response.headers["X-Content-Type-Options"] == "nosniff"
        request = urllib.request.Request(
            base + "/api/probe", data=b"x" * (1024 * 1024 + 1)
        )
        try:
            client.open(request, timeout=5)
            raise AssertionError("Oversized request was accepted")
        except urllib.error.HTTPError as error:
            assert error.code == 413
        started = time.monotonic()
        with client.open(base + "/api/stream", timeout=10) as response:
            assert response.readline() == b"data: first\n"
            assert time.monotonic() - started < 4, "SSE first event was buffered"
            assert b"data: last" in response.read()
        invalid = docker(
            "run", "--rm", "-e", "COPILOT_PROXY_MODE=untrusted", image, check=False
        )
        assert invalid.returncode != 0
        assert "COPILOT_PROXY_MODE must be" in invalid.stderr
        print(
            "Staging proxy: upstream, Origin, body limit, SSE and invalid-mode checks passed"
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
