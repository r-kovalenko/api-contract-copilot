import json

import pytest

from check_demo_receipt import verify


@pytest.mark.parametrize(
    "fault",
    [None, "copilot", "provider", "consumer", "missing", "duplicate", "schema", "ambiguous"],
)
def test_match_receipt(fault):
    revisions = dict(copilot="a" * 40, provider="b" * 40, consumer="c" * 40)
    checks = ["offline_evaluation", "saved_analysis_regression", "demo_mcp_smoke"]
    record = {"schema_version": 1, "commits": revisions.copy(), "passed": checks}
    if fault in revisions:
        record["commits"][fault] = "d" * 40
    if fault == "missing":
        checks.pop()
    if fault == "duplicate":
        checks.append(checks[0])
    if fault == "schema":
        record["schema_version"] = True
    raw = json.dumps(record)
    if fault == "ambiguous":
        raw = '{"passed":[],' + raw[1:]
    if fault:
        with pytest.raises(ValueError):
            verify(raw, **revisions)
    else:
        verify(raw, **revisions)
