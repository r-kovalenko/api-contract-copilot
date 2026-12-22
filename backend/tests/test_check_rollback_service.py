import json

import pytest

from check_rollback_service import verify

PREFIX = "arn:aws:ecs:us-east-1:123456789012:"
SERVICE = PREFIX + "service/demo/staging"
TASK = PREFIX + "task-definition:demo:3"


@pytest.mark.parametrize(
    "fault",
    [None, "wrong", "pending", "draining", "failed", "missing", "inactive", "revision", "scaled"],
)
def test_rollback_metadata(fault):
    counts = dict(taskDefinition=TASK, desiredCount=1, runningCount=1, pendingCount=0)
    primary = dict(**counts, status="PRIMARY", rolloutState="COMPLETED")
    service = dict(**counts, serviceArn=SERVICE, status="ACTIVE", deployments=[primary])
    data = {"services": [service], "failures": []}
    if fault == "wrong":
        service["serviceArn"] += "2"
    if fault == "pending":
        primary["pendingCount"] = 1
    if fault == "draining":
        service["deployments"].append({"status": "ACTIVE"})
    if fault == "failed":
        primary["rolloutState"] = "FAILED"
    if fault == "missing":
        data["failures"] = [{"reason": "MISSING"}]
    if fault == "inactive":
        service["status"] = "INACTIVE"
    if fault == "revision":
        primary["taskDefinition"] = TASK + "1"
    if fault == "scaled":
        service["runningCount"] = 0
    if fault:
        with pytest.raises(ValueError):
            verify(json.dumps(data), SERVICE, TASK)
    else:
        verify(json.dumps(data), SERVICE, TASK)
