import io
import json
import sys

import pytest

from check_ecr_scan import MAX_BYTES, evaluate, main

REGISTRY = "123456789012"
DIGEST = "sha256:" + "a" * 64


@pytest.fixture
def report():
    return {
        "registryId": REGISTRY,
        "repositoryName": "api-contract-copilot-staging/backend",
        "imageId": {"imageDigest": DIGEST},
        "imageScanStatus": {"status": "COMPLETE"},
        "imageScanFindings": {"findingSeverityCounts": {}, "findings": []},
    }


def check(report):
    return evaluate(json.dumps(report).encode(), REGISTRY, "backend", DIGEST)


@pytest.mark.parametrize(
    "severity", ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFORMATIONAL", "UNDEFINED"]
)
def test_policy_and_safe_output(monkeypatch, capsys, report, severity):
    scan = report["imageScanFindings"]
    scan["findingSeverityCounts"][severity] = 1
    scan["findings"].append({"severity": severity, "description": "synthetic-private"})
    monkeypatch.setattr(sys, "argv", ["check", REGISTRY, "backend", DIGEST])
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps(report).encode())))
    assert main() == int(severity in ("HIGH", "CRITICAL"))
    output = capsys.readouterr().out
    assert "synthetic-private" not in output and REGISTRY not in output
    assert json.loads(output)["counts"][severity] == 1


def test_empty_scan_with_explicit_totals(report):
    assert not check(report)["blocked"]
    report["repositoryName"] = "api-contract-copilot-staging/frontend"
    assert not evaluate(json.dumps(report).encode(), REGISTRY, "frontend", DIGEST)["blocked"]


@pytest.mark.parametrize(
    "change",
    [
        {"registryId": "000000000000"},
        {"repositoryName": "other"},
        {"imageId": {"imageDigest": "sha256:" + "b" * 64}},
        {"imageScanStatus": {"status": "IN_PROGRESS"}},
        {"nextToken": "more"},
        {"NextToken": "more"},
        {"imageScanFindings": {}},
    ],
)
def test_unusable_evidence(report, change):
    with pytest.raises((KeyError, ValueError)):
        check(report | change)


@pytest.mark.parametrize(
    "change",
    [
        {"findings": [{"severity": "HIGH"}]},
        {"findingSeverityCounts": {"LOW": 1}},
        {"findingSeverityCounts": {"HIGH": False}},
        {"findingSeverityCounts": {"HIGH": -1}},
        {"findingSeverityCounts": {"OTHER": 0}},
        {"enhancedFindings": [{}]},
    ],
)
def test_no_silent_partial_or_malformed_success(report, change):
    report["imageScanFindings"].update(change)
    with pytest.raises(ValueError):
        check(report)


@pytest.mark.parametrize(
    "raw",
    [b'{"a":1,"a":2}', b"invalid", b" " * (MAX_BYTES + 1)],
    ids=["duplicate", "malformed", "large"],
)
def test_bad_input(raw):
    with pytest.raises(ValueError):
        evaluate(raw, REGISTRY, "backend", DIGEST)
