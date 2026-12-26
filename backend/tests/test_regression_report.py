import json
from types import SimpleNamespace

import pytest

from evaluation.regression import EXPECTED, Regression


@pytest.mark.parametrize("fault", ["missing", "skipped", "failed", "teardown", None])
def test_required_scenarios(tmp_path, monkeypatch, fault):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(path))
    plugin = Regression()
    first = "tests/test_database_integration.py::test_real_demo_mcp_saved_analysis[both-down]"
    for node in EXPECTED:
        if node == first and fault == "missing":
            continue
        for phase in ("setup", "call", "teardown"):
            outcome = "passed"
            if node == first and phase == "call" and fault in ("failed", "skipped"):
                outcome = fault
            if node == first and phase == "teardown" and fault == "teardown":
                outcome = "failed"
            plugin.pytest_runtest_logreport(
                SimpleNamespace(nodeid=node, when=phase, outcome=outcome)
            )
    session = SimpleNamespace(exitstatus=0)
    plugin.pytest_sessionfinish(session, 0)
    data = json.loads((tmp_path / "test-results/regression.json").read_text(encoding="utf8"))
    assert data["scenarios_passed"] is (fault is None)
    assert data["incomplete"] == ([first] if fault else [])
    assert data["groups"]["Approval safety"] == {"required": 7, "passed": 7}
    assert data["groups"]["MCP availability"] == {"required": 4, "passed": 3 if fault else 4}
    assert data["groups"]["Trace coverage"] == {"required": 6, "passed": 6}
    summary = path.read_text(encoding="utf8")
    assert bool(session.exitstatus) == bool(fault)
    assert (first in summary) == bool(fault)
    assert "Trace coverage" in summary and "Approval safety" in summary
    if not fault:
        assert "7/7" in summary and "6/6" in summary
