"""Opt-in pytest plugin for mandatory, named CI regression scenarios."""

import json
import os
from pathlib import Path

import pytest

GROUPS = {
    "Approval safety": [
        "database_integration.py::test_approval_snapshot_restart_replay_and_no_execution",
        "database_integration.py::test_approval_wrong_project_principal_and_altered_payload",
        "database_integration.py::test_approval_expiry_and_rejection",
        "database_integration.py::test_approval_injected_text_never_self_approves",
        "database_integration.py::test_approval_concurrent_decisions_and_rollback",
        "database_integration.py::test_task_execution_concurrent_requests_create_one",
        "database_integration.py::test_task_rejects_unapproved_and_rejected",
    ],
    "MCP availability": [
        f"database_integration.py::test_real_demo_mcp_saved_analysis[{scenario}]"
        for scenario in ("healthy", "provider-down", "consumer-down", "both-down")
    ],
    "Trace coverage": [
        "telemetry.py::test_http_propagation_and_sensitive_headers_are_not_recorded",
        "telemetry.py::test_agent_tool_model_and_mcp_share_context_without_content",
        "telemetry.py::test_exception_payload_and_stack_are_never_exported",
        "telemetry.py::test_usage_and_retrieval_metadata_are_bounded",
        "telemetry.py::test_concurrent_contexts_do_not_leak",
        "trace_smoke.py::test_out_of_order_trace",
    ],
}
EXPECTED = {"tests/test_" + case for cases in GROUPS.values() for case in cases}


class Regression:
    def __init__(self):
        self.phases = {}

    def pytest_runtest_logreport(self, report):
        if report.nodeid in EXPECTED:
            self.phases.setdefault(report.nodeid, []).append((report.when, report.outcome))

    def results(self):
        success = [(phase, "passed") for phase in ("setup", "call", "teardown")]
        return {node for node, phases in self.phases.items() if phases == success}

    def pytest_sessionfinish(self, session, exitstatus):
        passed = self.results()
        lines = ["## Required regression scenarios", ""]
        groups = {}
        for label, cases in GROUPS.items():
            count = sum("tests/test_" + case in passed for case in cases)
            groups[label] = {"passed": count, "required": len(cases)}
            lines.append(f"- {label} — {count}/{len(cases)} passed")
        missing = EXPECTED - passed
        lines.extend(f"- Incomplete or failed `{node}`" for node in sorted(missing))
        summary = "\n".join(lines) + "\n"
        print(summary)
        output = Path("test-results/regression.json")
        output.parent.mkdir(exist_ok=True)
        payload = {
            "schema_version": 1,
            "groups": groups,
            "incomplete": sorted(missing),
            "scenarios_passed": not missing,
        }
        output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        if path := os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(path).open("a", encoding="utf-8") as stream:
                stream.write(summary)
        if missing and exitstatus == 0:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_configure(config):
    config.pluginmanager.register(Regression())
