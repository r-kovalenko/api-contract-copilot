"""Verify a settled single-task ALB target health response from stdin."""

import argparse
import json
import sys
from ipaddress import IPv4Address

from check_ecr_scan import unique_fields


def verify(raw, expected_ip):
    if len(raw) > 262144 or str(IPv4Address(expected_ip)) != expected_ip:
        raise ValueError
    rows = json.loads(raw, object_pairs_hook=unique_fields)["TargetHealthDescriptions"]
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError
    row = rows[0]
    target = row["Target"]
    if (
        target["Id"] != expected_ip
        or type(target["Port"]) is not int
        or target["Port"] != 8080
        or row["TargetHealth"]["State"] != "healthy"
        or row.get("AdministrativeOverride", {}).get("State", "no_override") != "no_override"
    ):
        raise ValueError


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("expected_ip")
    args = parser.parse_args()
    try:
        verify(sys.stdin.buffer.read(262145), args.expected_ip)
    except (ValueError, TypeError, KeyError, AttributeError, OSError, RecursionError):
        parser.error("Expected one healthy rollback task on port 8080 without an override")
    print("Rollback target health verified from supplied evidence.")
