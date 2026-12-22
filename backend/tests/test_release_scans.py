import io
import json
import sys
from datetime import UTC, datetime, timedelta

import pytest

from check_release_scans import main

REGISTRY = "123456789012"


@pytest.mark.parametrize(
    "case,expected",
    [
        ("complete", 0),
        ("fresh", 0),
        ("stale", 2),
        ("expired_during_review", 2),
        ("backend", 1),
        ("both", 1),
        ("frontend", 1),
        ("missing", 2),
        ("swapped", 2),
        ("digest", 2),
        ("registry", 2),
        ("repository", 2),
        ("attempt", 2),
        ("partial", 2),
        ("duplicate", 2),
    ],
)
def test_release_pair(tmp_path, monkeypatch, capsys, case, expected):
    timed = case in ("fresh", "stale", "expired_during_review")
    start = datetime.now(UTC)
    if case == "expired_during_review":

        class ReadClock(datetime):
            @classmethod
            def now(cls, tz=None):
                return start

        class DecisionClock(datetime):
            @classmethod
            def now(cls, tz=None):
                return start + timedelta(seconds=30)

        monkeypatch.setattr("check_ecr_scan.datetime", ReadClock)
        monkeypatch.setattr("check_release_scans.datetime", DecisionClock)
    paths = []
    images = {}
    for component, letter in (("backend", "a"), ("frontend", "b")):
        digest = "sha256:" + letter * 64
        images[component] = f"ghcr.io/r-kovalenko/api-contract-copilot-{component}@{digest}"
        severity = "HIGH" if case == component else "LOW"
        if case == "both":
            severity = "CRITICAL" if component == "frontend" else "HIGH"
        report = {
            "registryId": REGISTRY,
            "repositoryName": f"api-contract-copilot-staging/{component}",
            "imageId": {"imageDigest": digest},
            "imageScanStatus": {"status": "COMPLETE"},
            "imageScanFindings": {
                "findingSeverityCounts": {severity: 1},
                "findings": [{"severity": severity, "description": "synthetic-private"}],
            },
        }
        if timed:
            now = start.isoformat()
            if case == "expired_during_review" and component == "backend":
                now = (start - timedelta(hours=24) + timedelta(seconds=15)).isoformat()
            report["imageScanFindings"].update(
                imageScanCompletedAt=now,
                vulnerabilitySourceUpdatedAt=0
                if case == "stale" and component == "frontend"
                else now,
            )
        path = tmp_path / component
        paths.append(str(path))
        if component == "frontend":
            if case == "missing":
                continue
            if case == "digest":
                report["imageId"]["imageDigest"] = "sha256:" + "c" * 64
            if case == "registry":
                report["registryId"] = "000000000000"
        path.write_text(json.dumps(report), encoding="utf8")
    if case == "swapped":
        paths.reverse()
    if case == "partial":
        del images["frontend"]
    if case == "repository":
        images["frontend"] = images["backend"]
    candidate = json.dumps(
        {
            "images": images,
            "commit": "c" * 40,
            "attempt": True if case == "attempt" else 1,
            "run_id": 5,
            "extra": "synthetic-private",
        }
    )
    if case == "duplicate":
        candidate = '{"run_id":4,' + candidate[1:]
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(candidate.encode())))
    monkeypatch.setattr(
        sys, "argv", ["check", REGISTRY, "--backend", paths[0], "--frontend", paths[1]]
    )
    if timed:
        sys.argv.extend(["--max-age-hours", "24"])
    if expected == 2:
        with pytest.raises(SystemExit) as error:
            main()
        assert error.value.code == 2
    else:
        assert main() == expected
    out, err = capsys.readouterr()
    assert "synthetic-private" not in out + err
    if expected == 2:
        assert not out
    else:
        result = json.loads(out)
        assert set(result["scans"]) == {"backend", "frontend"}
        assert result["blocked"] is bool(expected)
        totals = result["severity_totals"]
        assert sum(totals.values()) == 2
        assert totals["HIGH"] == int(bool(expected))
        assert totals["CRITICAL"] == int(case == "both")
        blocked = ["backend", "frontend"] if case == "both" else ([case] if expected else [])
        assert result["blocked_components"] == blocked
        if case == "fresh":
            assert len({s["verified_times"]["checkedAt"] for s in result["scans"].values()}) == 1
