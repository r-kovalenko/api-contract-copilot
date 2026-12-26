import json

import pytest

from check_rollback_target import verify

IP = "10.0.0.42"


@pytest.mark.parametrize(
    "fault", [None, "old", "port", "unhealthy", "draining", "extra", "empty", "override"]
)
def test_settled_target(fault):
    row = {
        "Target": {
            "Id": "10.0.0.1" if fault == "old" else IP,
            "Port": 8000 if fault == "port" else 8080,
        },
        "TargetHealth": {"State": fault if fault in ("unhealthy", "draining") else "healthy"},
    }
    if fault == "override":
        row["AdministrativeOverride"] = {"State": "zonal_shift_active"}
    rows = [] if fault == "empty" else [row, row] if fault == "extra" else [row]
    raw = json.dumps({"TargetHealthDescriptions": rows})
    if fault:
        with pytest.raises(ValueError):
            verify(raw, IP)
    else:
        verify(raw, IP)
