import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/staging-scan-review.yml"
CONFIG = yaml.load(WORKFLOW.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
JOB = CONFIG["jobs"]["review"]
STEPS = JOB["steps"]
BASH = "C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else "bash"


def test_review_access():
    assert list(CONFIG["on"]) == ["workflow_dispatch"]
    assert CONFIG["permissions"] == {}
    assert JOB["environment"] == "staging"
    assert JOB["if"] == (
        "github.ref == 'refs/heads/main' && github.repository == 'r-kovalenko/api-contract-copilot'"
    )
    assert JOB["permissions"] == {"contents": "read", "actions": "read", "id-token": "write"}
    for step in STEPS:
        if "uses" in step:
            assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", step["uses"])
        assert "${{" not in step.get("run", "")
    auth = STEPS[3]["with"]
    assert auth["role-to-assume"] == "${{ vars.AWS_SCAN_REVIEW_ROLE_ARN }}"
    assert auth["output-env-credentials"] == "false"
    assert STEPS[-1]["if"] == "${{ !cancelled() && steps.scan.outputs.report == 'true' }}"
    assert STEPS[-1]["with"]["path"] == "${{ runner.temp }}/scan-review.json"


def execute(tmp_path, step_id, stub, **values):
    script = next(s["run"] for s in STEPS if s.get("id") == step_id)
    output = tmp_path / "output"
    result = subprocess.run(
        [BASH, "-e", "-c", "python() { " + stub + "; }\n" + script],
        cwd=tmp_path,
        env={**os.environ, "RUNNER_TEMP": ".", "GITHUB_OUTPUT": "output", **values},
        check=False,
    )
    return result.returncode, output.read_text() if output.exists() else ""


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"ROLE": "arn:aws:iam::123456789012:role/publish"},
        {"SOURCE_SHA": "bad"},
        {"SOURCE_RUN": "-1"},
        {"MAX_AGE": "0"},
        {"AWS_REGION": "us-east-1; exit 0"},
    ],
)
def test_validate_before_assuming_role(tmp_path, bad):
    values = dict(
        ROLE="arn:aws:iam::123456789012:role/api-contract-copilot-staging-scan-review",
        SOURCE_RUN="12",
        SOURCE_SHA="a" * 40,
        MAX_AGE="24",
        AWS_REGION="us-east-1",
    )
    result = execute(tmp_path, "candidate", 'echo "{}"', **(values | bad))
    assert result == ((1, "") if bad else (0, "registry=123456789012\n"))
    assert (tmp_path / "candidate.json").exists() == (not bad)


@pytest.mark.parametrize("status", [0, 1, 2])
def test_report_preserves_failure(tmp_path, status):
    (tmp_path / "candidate.json").write_text("{}")
    result = execute(
        tmp_path,
        "scan",
        f'echo "{{}}"; return {status}',
        AWS_ACCESS_KEY_ID="synthetic",
        AWS_SECRET_ACCESS_KEY="synthetic",
        AWS_SESSION_TOKEN="synthetic",
        REGISTRY="123456789012",
        AWS_REGION="us-east-1",
        MAX_AGE="24",
    )
    assert result == (status, "report=true\n" if status < 2 else "")


@pytest.mark.parametrize(
    "missing", ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"]
)
def test_missing_role_output_stops_before_scan(tmp_path, missing):
    (tmp_path / "candidate.json").write_text("{}")
    credentials = dict(
        AWS_ACCESS_KEY_ID="fake", AWS_SECRET_ACCESS_KEY="fake", AWS_SESSION_TOKEN="fake"
    )
    credentials[missing] = ""
    assert execute(tmp_path, "scan", 'echo "{}"', **credentials) == (2, "")
    assert not (tmp_path / "scan-review.json").exists()
