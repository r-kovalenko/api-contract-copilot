import json
import subprocess

import pytest
import rehearse_demo as demo


def test_record_only_verified_commits_and_checks(tmp_path, monkeypatch):
    output = tmp_path / "record.json"
    monkeypatch.setattr(demo, "rehearse", lambda root: None)
    monkeypatch.setattr(
        demo, "clean_revision", lambda path: demo.PINS.get(path.name, "c" * 40)
    )
    demo.record_rehearsal(tmp_path, output)
    assert json.loads(output.read_text()) == {
        "schema_version": 1,
        "commits": {"copilot": "c" * 40, **demo.PINS},
        "passed": ["demo_mcp_smoke", "offline_evaluation", "saved_analysis_regression"],
    }
    with pytest.raises(FileExistsError):
        demo.record_rehearsal(tmp_path, output)


@pytest.mark.parametrize("failure", ["dirty", "changed", "wrong_pin", "test_failure"])
def test_failed_rehearsal_creates_no_record(tmp_path, monkeypatch, failure):
    output = tmp_path / "record.json"
    revisions = iter(["a" * 40, "b" * 40 if failure == "changed" else "a" * 40])

    def git(*args, cwd, capture):
        if "status" in args:
            return " M private-file" if failure == "dirty" else ""
        if cwd == demo.BACKEND.parent:
            return next(revisions)
        return "e" * 40 if failure == "wrong_pin" else demo.PINS[cwd.name]

    def rehearsal(root):
        if failure == "test_failure":
            raise subprocess.CalledProcessError(1, ["pytest"])

    monkeypatch.setattr(demo, "run", git)
    monkeypatch.setattr(demo, "rehearse", rehearsal)
    with pytest.raises((ValueError, subprocess.CalledProcessError)):
        demo.record_rehearsal(tmp_path, output)
    assert not output.exists()


@pytest.mark.parametrize(
    "endpoint", ["unix:///var/run/docker.sock", "npipe:////./pipe/docker_engine"]
)
def test_local_docker_check(monkeypatch, endpoint):
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setattr(demo.shutil, "which", lambda tool: tool)
    calls = []

    def fake(*args, **kwargs):
        calls.append(args[1])
        return endpoint if args[1] == "context" else "linux"

    monkeypatch.setattr(demo, "run", fake)
    assert demo.prerequisites() == []
    assert calls == ["context", "info"]


def test_reject_remote_before_contact(monkeypatch):
    monkeypatch.setattr(demo.shutil, "which", lambda tool: tool)
    monkeypatch.setenv("DOCKER_HOST", "tcp://remote.example.com")

    def inspect(*args, **kwargs):
        assert args[1] == "context"
        return "ssh://remote.example.com"

    monkeypatch.setattr(demo, "run", inspect)
    assert "DOCKER_HOST" in demo.prerequisites()[0]
    monkeypatch.delenv("DOCKER_HOST")
    assert "local Docker" in demo.prerequisites()[0]


def test_missing_tools(monkeypatch):
    monkeypatch.setattr(demo.shutil, "which", lambda tool: None)
    assert len(demo.prerequisites()) == 3


def test_reviewed_demo_pins():
    workflow = (demo.BACKEND.parent / ".github/workflows/ci.yml").read_text(
        encoding="utf8"
    )
    for name, revision in demo.PINS.items():
        assert (
            f"repository: r-kovalenko/api-{name}-demo\n          ref: {revision}"
            in workflow
        )


@pytest.mark.parametrize("failure", ["evaluation.run", "pytest", None])
def test_isolated_rehearsal_cleans_up(tmp_path, monkeypatch, failure):
    monkeypatch.setenv("POSTGRES_PASSWORD", "existing")
    monkeypatch.setattr(demo.secrets, "token_hex", lambda size: "synthetic-random")
    monkeypatch.setenv("TEST_DATABASE_URL", "existing")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic")
    monkeypatch.setattr(demo, "install", lambda root, requirements: "python")
    calls = []

    def fake_run(*args, **kwargs):
        calls.append(args)
        if args[:2] == ("docker", "run"):
            assert "127.0.0.1::5432" in args
            assert kwargs["env"]["POSTGRES_PASSWORD"] == "synthetic-random"
            assert "synthetic-random" not in " ".join(args)
            return "created"
        if args[:2] == ("docker", "port"):
            return "127.0.0.1:51234"
        if "evaluation.run" in args or "pytest" in args:
            if "evaluation.run" in args:
                assert args[-2:] == ("--output", tmp_path / "evaluation.json")
            env = kwargs["env"]
            assert "OPENAI_API_KEY" not in env
            assert "POSTGRES_PASSWORD" not in env
            assert ":synthetic-random@" in env["TEST_DATABASE_URL"]
            assert env["LLM_ENABLE_LIVE"] == "0"
            assert env["REQUIRE_DATABASE_TESTS"] == "1"
            assert env["TEST_DATABASE_URL"].endswith("@127.0.0.1:51234/demo_test")
            assert set(json.loads(env["DEMO_MCP_ENDPOINTS"])) == {
                "provider",
                "consumer",
            }
            if failure in args:
                raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(demo, "run", fake_run)
    if failure:
        with pytest.raises(subprocess.CalledProcessError):
            demo.rehearse(tmp_path)
    else:
        demo.rehearse(tmp_path)
    stages = [args[2] for args in calls if "evaluation.run" in args or "pytest" in args]
    assert stages == (
        ["evaluation.run"]
        if failure == "evaluation.run"
        else ["evaluation.run", "pytest"]
    )
    assert calls[-1] == ("docker", "rm", "-f", "created")


@pytest.mark.parametrize(
    "mapping",
    [
        "0.0.0.0:5432",
        "127.0.0.1:0",
        "127.0.0.1:65536",
        "127.0.0.1:5432\n127.0.0.1:5433",
        "localhost:5432",
        "",
    ],
)
def test_rejects_unexpected_database_binding(mapping):
    with pytest.raises(ValueError):
        demo.loopback_port(mapping)


def test_runtime_diagnostics(monkeypatch):
    import platform
    from types import SimpleNamespace

    monkeypatch.setattr(demo, "sys", SimpleNamespace(version_info=(3, 11)))
    monkeypatch.setattr(platform, "machine", lambda: "unknown")
    monkeypatch.setattr(demo.shutil, "which", lambda tool: None)
    problems = demo.prerequisites()
    assert any("Python 3.12" in problem for problem in problems)
    assert any("Unsupported oasdiff platform" in problem for problem in problems)


def test_workflow_publishes_only_successful_receipt():
    import yaml

    path = demo.BACKEND.parent / ".github/workflows/demo-rehearsal.yml"
    config = yaml.load(path.read_text(encoding="utf8"), Loader=yaml.BaseLoader)
    rehearsal, upload = config["jobs"]["rehearse"]["steps"][-2:]
    assert (
        rehearsal["run"]
        == 'python scripts/rehearse_demo.py --record "$RUNNER_TEMP/demo-receipt.json"'
    )
    assert "continue-on-error" not in rehearsal
    assert upload["uses"].startswith("actions/upload-artifact@")
    assert "if" not in upload
    assert upload["with"]["path"] == "${{ runner.temp }}/demo-receipt.json"
    assert upload["with"]["if-no-files-found"] == "error"
    assert upload["with"]["retention-days"] == "7"
