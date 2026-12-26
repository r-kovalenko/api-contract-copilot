"""Review a fresh ECS describe-services response after single-task rollback."""

import argparse
import json
import re
import sys

from check_ecr_scan import unique_fields


def verify(raw, service, task):
    if len(raw) > 262144:
        raise ValueError
    match = re.fullmatch(
        r"(arn:aws:ecs:[a-z]+-[a-z]+-[0-9]+:[0-9]{12}:)service/[\w-]+/[\w-]+", service
    )
    if not match or not re.fullmatch(
        re.escape(match[1]) + r"task-definition:[\w-]+:[1-9][0-9]*", task
    ):
        raise ValueError
    data = json.loads(raw, object_pairs_hook=unique_fields)
    if data["failures"] != [] or len(data["services"]) != 1:
        raise ValueError
    row = data["services"][0]
    if row["serviceArn"] != service or row["status"] != "ACTIVE" or len(row["deployments"]) != 1:
        raise ValueError
    primary = row["deployments"][0]
    if primary["status"] != "PRIMARY" or primary["rolloutState"] != "COMPLETED":
        raise ValueError
    for item in (row, primary):
        if item["taskDefinition"] != task:
            raise ValueError
        for key, count in (("desiredCount", 1), ("runningCount", 1), ("pendingCount", 0)):
            if type(item[key]) is not int or item[key] != count:
                raise ValueError


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service_arn")
    parser.add_argument("task_arn")
    args = parser.parse_args()
    try:
        verify(sys.stdin.buffer.read(262145), args.service_arn, args.task_arn)
    except (ValueError, KeyError, TypeError, RecursionError, OSError, IndexError):
        parser.error("Expected a settled single-task service at the selected rollback revision")
    print("Service metadata matches the rollback revision. Check target health separately.")
