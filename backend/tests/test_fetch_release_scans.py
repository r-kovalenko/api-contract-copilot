import io
import json
import subprocess
import sys
from datetime import UTC, datetime

import pytest

from check_release_scans import main

ACCOUNT = "123456789012"
DIGESTS = {"backend": "sha256:" + "a" * 64, "frontend": "sha256:" + "b" * 64}


@pytest.mark.parametrize(
    "case,exit_code,calls",
    [
        ("clean", 0, 2),
        ("high", 1, 2),
        ("wrong_digest", 2, 2),
        ("timeout", 2, 2),
        ("denied", 2, 2),
        ("stale", 2, 2),
        ("invalid_region", 2, 0),
        ("mixed", 2, 0),
        ("bad_candidate", 2, 0),
        ("missing_window", 2, 0),
        ("bad_account", 2, 0),
    ],
)
def test_fetch_pair(monkeypatch, capsys, case, exit_code, calls):
    images = {
        key: f"ghcr.io/r-kovalenko/api-contract-copilot-{key}@{value}"
        for key, value in DIGESTS.items()
    }
    if case == "bad_candidate":
        images["frontend"] += " --debug"
    candidate = json.dumps({"commit": "c" * 40, "run_id": 4, "attempt": 1, "images": images})
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(candidate.encode())))
    args = ["check", ACCOUNT, "--region", "ca-central-1"]
    if case == "invalid_region":
        args[-1] = "other"
    if case == "bad_account":
        args[1] = "bad"
    if case != "missing_window":
        args.extend(["--max-age-hours", "24"])
    if case == "mixed":
        args.extend(["--backend", "other.json"])
    monkeypatch.setattr(sys, "argv", args)
    requested = []

    def aws(command, *, stdin, stdout, stderr, timeout, check):
        component = list(DIGESTS)[len(requested)]
        requested.append(component)
        assert command == [
            "aws",
            "ecr",
            "describe-image-scan-findings",
            "--region",
            "ca-central-1",
            "--registry-id",
            ACCOUNT,
            "--repository-name",
            f"api-contract-copilot-staging/{component}",
            "--image-id",
            f"imageDigest={DIGESTS[component]}",
            "--output",
            "json",
            "--no-cli-pager",
            "--no-cli-auto-prompt",
        ]
        assert stdin == stderr == subprocess.DEVNULL and check and timeout == 60
        now = datetime.now(UTC).isoformat()
        scan = {
            "findingSeverityCounts": {},
            "findings": [],
            "imageScanCompletedAt": now,
            "vulnerabilitySourceUpdatedAt": now,
        }
        digest = DIGESTS[component]
        if component == "frontend":
            if case == "timeout":
                raise subprocess.TimeoutExpired(command, timeout)
            if case == "denied":
                raise subprocess.CalledProcessError(1, command, stderr="synthetic-private")
            if case == "stale":
                scan["imageScanCompletedAt"] = 0
            if case == "wrong_digest":
                digest = DIGESTS["backend"]
            if case == "high":
                scan.update(findingSeverityCounts={"HIGH": 1}, findings=[{"severity": "HIGH"}])
        stdout.write(
            json.dumps(
                {
                    "registryId": ACCOUNT,
                    "repositoryName": f"api-contract-copilot-staging/{component}",
                    "imageId": {"imageDigest": digest},
                    "imageScanStatus": {"status": "COMPLETE"},
                    "imageScanFindings": scan,
                    "description": "synthetic-private",
                }
            ).encode()
        )

    monkeypatch.setattr(subprocess, "run", aws)
    if exit_code == 2:
        with pytest.raises(SystemExit) as error:
            main()
        assert error.value.code == 2
    else:
        assert main() == exit_code
    assert len(requested) == calls
    out, err = capsys.readouterr()
    assert "synthetic-private" not in out + err and ACCOUNT not in out + err
    if exit_code == 2:
        assert not out
    else:
        assert json.loads(out)["blocked"] is bool(exit_code)
