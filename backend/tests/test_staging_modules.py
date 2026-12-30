import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/test_staging_modules.sh"
BASH = "C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else "bash"


@pytest.mark.parametrize("case", ["empty", "valid", "missing", "failed"])
def test_module_discovery(tmp_path, case):
    (tmp_path / "foundation").mkdir()
    (tmp_path / "foundation/.terraform.lock.hcl").touch()
    if case != "empty":
        for name in ("staging-one", "staging-two"):
            root = tmp_path / "modules" / name
            (root / "tests").mkdir(parents=True)
            (root / "main.tf").touch()
            if case != "missing":
                (root / "tests/example.tftest.hcl").touch()
    stub = 'terraform() { echo "$@"; [[ "$1" != "test" || "$CASE" != "failed" ]]; }\n'
    result = subprocess.run(
        [BASH, "-c", stub + SCRIPT.read_text(encoding="utf8")],
        cwd=tmp_path,
        env=dict(os.environ, CASE=case),
        text=True,
        capture_output=True,
        timeout=15,
    )
    assert (result.returncode == 0) == (case in ("empty", "valid"))
    if case == "valid":
        assert (
            result.stdout.splitlines()
            == [
                "fmt -check -recursive",
                "init -input=false -backend=false -lockfile=readonly",
                "validate",
                "test",
            ]
            * 2
        )
