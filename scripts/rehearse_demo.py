"""Rehearse the three-repository API demo with a disposable local database."""

import argparse
import json
import os
import re
import runpy
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
PINS = {
    "provider": "d38ce364596aab9b15605add5a22471f6e60d2ea",
    "consumer": "d299b3043f56417b938f3e8eab28185bc575775a",
}


def run(*args, cwd=BACKEND, env=None, capture=False, timeout=300):
    result = subprocess.run(
        args,
        cwd=cwd,
        env=env,
        timeout=timeout,
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
    )
    return result.stdout.strip() if capture else None


def install(root, requirements):
    print(f"Installing {requirements.parent.name} dependencies", flush=True)
    venv = root / ".venv"
    run(sys.executable, "-m", "venv", venv)
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    run(
        python,
        "-m",
        "pip",
        "install",
        "--no-compile",
        "-q",
        "-r",
        requirements,
        cwd=requirements.parent,
        timeout=1200,
    )
    return str(python)


def loopback_port(mapping: str) -> int:
    match = re.fullmatch(r"127\.0\.0\.1:([1-9][0-9]{0,4})", mapping)
    if not match or int(match[1]) > 65535:
        raise ValueError("Expected a single loopback database port")
    return int(match[1])


def prerequisites():
    problems = []
    if sys.version_info < (3, 12):
        problems.append("Run the rehearsal with Python 3.12 or newer")
    # Reuse the installer's platform allowlist without importing the backend stack.
    pins = runpy.run_path(str(BACKEND / "app" / "oasdiff_pin.py"))
    try:
        pins["platform_key"]()
    except RuntimeError as error:
        problems.append(str(error))
    for tool in ("git", "rg", "docker"):
        if not shutil.which(tool):
            problems.append(f"Install {tool} and add it to PATH")
    if not shutil.which("docker"):
        return problems
    if os.environ.get("DOCKER_HOST"):
        return problems + ["Unset DOCKER_HOST and select a local Docker context"]
    try:
        endpoint = run(
            "docker",
            "context",
            "inspect",
            "--format",
            "{{.Endpoints.docker.Host}}",
            capture=True,
            timeout=10,
        )
        if not endpoint.startswith(("unix:///", "npipe:////./pipe/")):
            return problems + ["Select a local Docker socket or Windows named pipe"]
        system = run(
            "docker", "info", "--format", "{{.OSType}}", capture=True, timeout=15
        )
        if system != "linux":
            problems.append("Switch Docker to Linux containers")
    except (OSError, subprocess.SubprocessError):
        problems.append("Start Docker and check local daemon access")
    return problems


def rehearse(root):
    python = install(root, BACKEND / "requirements-dev.txt")
    run(python, "install_oasdiff.py")
    endpoints = {}
    for name, revision in PINS.items():
        path = root / name
        url = f"https://github.com/r-kovalenko/api-{name}-demo.git"
        run("git", "init", "-q", path)
        run("git", "fetch", "--depth=1", url, revision, cwd=path)
        run("git", "checkout", "--detach", revision, cwd=path)
        endpoints[name] = {
            "checkout": str(path),
            "python": install(path, path / "requirements-runtime.txt"),
        }

    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "PATH",
            "HOME",
            "TMP",
            "TEMP",
            "TMPDIR",
            "SYSTEMROOT",
            "USERPROFILE",
            "LOCALAPPDATA",
            "COMSPEC",
            "PATHEXT",
            "LANG",
        }
    }
    env.update(
        DEMO_MCP_ENDPOINTS=json.dumps(endpoints),
        LLM_PROVIDER="fake",
        LLM_ENABLE_LIVE="0",
        REQUIRE_DATABASE_TESTS="1",
        APP_ENV="local",
    )
    run(python, "-m", "app.demo_mcp_smoke", env=env)
    password = secrets.token_hex(32)
    container = run(
        "docker",
        "run",
        "--rm",
        "-d",
        "-p",
        "127.0.0.1::5432",
        "-e",
        "POSTGRES_DB=demo_test",
        "-e",
        "POSTGRES_PASSWORD",
        "pgvector/pgvector:pg17",
        env={**os.environ, "POSTGRES_PASSWORD": password},
        capture=True,
    )
    try:
        port = loopback_port(run("docker", "port", container, "5432/tcp", capture=True))
        env["TEST_DATABASE_URL"] = (
            f"postgresql+psycopg://postgres:{password}@127.0.0.1:{port}/demo_test"
        )
        for _ in range(30):
            try:
                run(
                    "docker",
                    "exec",
                    container,
                    "pg_isready",
                    "-q",
                    "-h",
                    "127.0.0.1",
                    "-U",
                    "postgres",
                    "-d",
                    "demo_test",
                    timeout=5,
                )
                break
            except subprocess.CalledProcessError:
                time.sleep(1)
        else:
            raise RuntimeError("Demo database did not become ready")
        print("Checking offline retrieval and contract comparisons", flush=True)
        run(
            python,
            "-m",
            "evaluation.run",
            "--output",
            root / "evaluation.json",
            env=env,
        )
        run(
            python,
            "-m",
            "pytest",
            "-v",
            "tests/test_database_integration.py",
            "-k",
            "real_demo_mcp_saved_analysis",
            env=env,
        )
    finally:
        run("docker", "rm", "-f", container, timeout=30)


def clean_revision(path):
    revision = run("git", "rev-parse", "HEAD", cwd=path, capture=True)
    if not re.fullmatch("[0-9a-f]{40}", revision) or run(
        "git",
        "status",
        "--porcelain",
        "--untracked-files=normal",
        cwd=path,
        capture=True,
    ):
        raise ValueError("Recording requires a clean Git checkout")
    return revision


def record_rehearsal(root, output):
    if output.exists():
        raise FileExistsError("Choose a new rehearsal record path")
    revision = clean_revision(BACKEND.parent)
    rehearse(root)
    if clean_revision(BACKEND.parent) != revision:
        raise ValueError("Main checkout changed during rehearsal")
    demos = {name: clean_revision(root / name) for name in PINS}
    if demos != PINS:
        raise ValueError("Unexpected demo revisions")
    record = {
        "schema_version": 1,
        "commits": {"copilot": revision, **demos},
        "passed": ["demo_mcp_smoke", "offline_evaluation", "saved_analysis_regression"],
    }
    with output.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--record", type=Path, help="Save successful rehearsal revisions as JSON"
    )
    mode.add_argument(
        "--check", action="store_true", help="Check runtime, tools and Docker only"
    )
    args = parser.parse_args()
    problems = prerequisites()
    if problems:
        raise SystemExit("\n".join(problems))
    if args.check:
        print(
            "Python, oasdiff platform, Git, ripgrep and local Linux Docker checks passed"
        )
        raise SystemExit(0)
    with tempfile.TemporaryDirectory(prefix="copilot-demo-") as directory:
        root = Path(directory).resolve()
        if args.record:
            try:
                record_rehearsal(root, args.record)
            except (ValueError, OSError) as error:
                parser.error(str(error))
        else:
            rehearse(root)
