import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/release-review.yml"
STEPS = yaml.load(WORKFLOW.read_text(encoding="utf8"), Loader=yaml.BaseLoader)["jobs"]["review"][
    "steps"
]


@pytest.mark.parametrize("data", [b"private synthetic draft\r\n", b"", None])
def test_handover_checksum(tmp_path, data):
    verify, checksum, upload = STEPS[-3:]
    assert "--handover" in verify["run"]
    assert checksum["shell"] == "python" and "env" not in checksum
    assert "if" not in upload
    assert upload["with"]["path"].splitlines() == [
        "${{ runner.temp }}/handover.md",
        "${{ runner.temp }}/handover.sha256",
    ]
    if data is not None:
        (tmp_path / "handover.md").write_bytes(data)
    summary = tmp_path / "summary"
    result = subprocess.run(
        [sys.executable, "-I", "-c", checksum["run"]],
        env={**os.environ, "RUNNER_TEMP": str(tmp_path), "GITHUB_STEP_SUMMARY": str(summary)},
        timeout=10,
        capture_output=True,
    )
    record = tmp_path / "handover.sha256"
    if not data:
        assert result.returncode != 0
        assert not record.exists() and not summary.exists()
        return
    assert result.returncode == 0
    digest = hashlib.sha256(data).hexdigest()
    assert record.read_text(encoding="ascii") == f"{digest}  handover.md\n"
    assert summary.read_text(encoding="utf8") == f"Draft handover SHA-256: `{digest}`\n"


@pytest.mark.parametrize(
    "fault", [None, "edited", "summary", "filename", "missing", "oversized", "empty"]
)
def test_verify_download(tmp_path, fault):
    script = Path(__file__).resolve().parents[2] / "scripts/verify_handover.py"
    draft = {"empty": b"", "oversized": b"x" * (1024 * 1024 + 1)}.get(fault, b"private draft")
    digest = hashlib.sha256(draft).hexdigest()
    name = "../outside" if fault == "filename" else "handover.md"
    if fault != "missing":
        (tmp_path / "handover.sha256").write_bytes(f"{digest}  {name}\n".encode())
    (tmp_path / "handover.md").write_bytes(b"private edit" if fault == "edited" else draft)
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            str(script),
            str(tmp_path),
            "0" * 64 if fault == "summary" else digest,
        ],
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == (2 if fault else 0)
    assert b"private" not in result.stdout + result.stderr
