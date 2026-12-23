import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/rehearse_restore.sh"
BASH = "C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else "bash"


def test_rehearsal_syntax():
    subprocess.run([BASH, "-n", SCRIPT.name], cwd=SCRIPT.parent, check=True, timeout=10)


@pytest.mark.parametrize("enabled", [True, False])
def test_summary_append(tmp_path, enabled):
    script = SCRIPT.read_text(encoding="utf8")
    tail = script[script.index('if [[ -n "${GITHUB_STEP_SUMMARY:-}"') :]
    path = tmp_path / "summary"
    path.write_text("Earlier checks\n")
    env = dict(
        os.environ,
        GITHUB_STEP_SUMMARY="summary" if enabled else "",
        restore_seconds="15",
        rollback_seconds="2",
        schema_seconds="8",
    )
    subprocess.run([BASH, "-eu", "-c", tail], cwd=tmp_path, env=env, check=True, timeout=10)
    output = path.read_text()
    assert output.startswith("Earlier checks\n")
    if enabled:
        assert [
            line.split("|")[2].strip() for line in output.splitlines() if line.startswith("| ")
        ][2:] == ["15", "2", "8"]
    else:
        assert output == "Earlier checks\n"
