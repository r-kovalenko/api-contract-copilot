import io
import json
import sys
from datetime import UTC, datetime

import pytest

from check_ecr_scan import MAX_BYTES, evaluate, main, require_fresh

NOW = datetime(2026, 1, 2, tzinfo=UTC)
TIMES = {
    "imageScanCompletedAt": "2026-01-02T01:00:00+01:00",
    "vulnerabilitySourceUpdatedAt": datetime(2026, 1, 1, tzinfo=UTC).timestamp(),
}


def test_age_limit_includes_boundary_and_normalizes_offsets():
    assert require_fresh(TIMES, 24, NOW) == {
        "checkedAt": "2026-01-02T00:00:00+00:00",
        "imageScanCompletedAt": "2026-01-02T00:00:00+00:00",
        "vulnerabilitySourceUpdatedAt": "2026-01-01T00:00:00+00:00",
    }


@pytest.mark.parametrize("field", TIMES)
@pytest.mark.parametrize(
    "bad",
    [
        "2025-12-31T23:59:59Z",
        "2026-01-02T00:00:01Z",
        "2026-01-01T12:00:00",
        "invalid",
        True,
        None,
    ],
)
def test_bad_evidence_times(field, bad):
    with pytest.raises(ValueError):
        require_fresh({**TIMES, field: bad}, 24, NOW)


@pytest.mark.parametrize("hours", [0, -1])
def test_nonpositive_limit(hours):
    with pytest.raises(ValueError):
        require_fresh(TIMES, hours, NOW)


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


def test_only_reviewed_times_are_published(report):
    timestamp = datetime.now(UTC).isoformat()
    report["imageScanFindings"].update(
        imageScanCompletedAt=timestamp,
        vulnerabilitySourceUpdatedAt=timestamp,
        checkedAt="untrusted",
        privateField="synthetic-private",
    )
    assert check(report)["verified_times"] is None
    result = evaluate(json.dumps(report).encode(), REGISTRY, "backend", DIGEST, 24)
    times = result["verified_times"]
    assert times["imageScanCompletedAt"] == times["vulnerabilitySourceUpdatedAt"] == timestamp
    assert datetime.fromisoformat(times["checkedAt"]) >= datetime.fromisoformat(timestamp)
    assert "synthetic-private" not in json.dumps(result)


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
        {"NextToken": False},
        {"nextToken": 0},
        {"nextToken": ""},
        {"NextToken": []},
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
        {"enhancedFindings": False},
        {"enhancedFindings": {}},
        {"enhancedFindings": None},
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


def test_complete_basic_scan_with_explicit_empty_enhanced_list(report):
    report["imageScanFindings"]["enhancedFindings"] = []
    assert not check(report)["blocked"]
