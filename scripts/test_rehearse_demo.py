import json
import subprocess

import pytest
import rehearse_demo as demo


def test_reviewed_demo_pins():
    workflow = (demo.BACKEND.parent / ".github/workflows/ci.yml").read_text(
        encoding="utf8"
    )
    for name, revision in demo.PINS.items():
        assert (
            f"repository: r-kovalenko/api-{name}-demo\n          ref: {revision}"
            in workflow
        )


def test_isolated_rehearsal_cleans_up_after_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_DATABASE_URL", "existing")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic")
    monkeypatch.setattr(demo, "install", lambda root, requirements: "python")
    calls = []

    def fake_run(*args, **kwargs):
        calls.append(args)
        if args[:2] == ("docker", "run"):
            assert "127.0.0.1::5432" in args
            return "created"
        if args[:2] == ("docker", "port"):
            return "127.0.0.1:51234"
        if "pytest" in args:
            env = kwargs["env"]
            assert "OPENAI_API_KEY" not in env
            assert env["LLM_ENABLE_LIVE"] == "0"
            assert env["REQUIRE_DATABASE_TESTS"] == "1"
            assert env["TEST_DATABASE_URL"].endswith("@127.0.0.1:51234/demo_test")
            assert set(json.loads(env["DEMO_MCP_ENDPOINTS"])) == {
                "provider",
                "consumer",
            }
            raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(demo, "run", fake_run)
    with pytest.raises(subprocess.CalledProcessError):
        demo.rehearse(tmp_path)
    assert calls[-1] == ("docker", "rm", "-f", "created")
