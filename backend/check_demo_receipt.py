"""Compare a rehearsal receipt on stdin with independently reviewed commit IDs."""

import argparse
import json
import re
import sys

from check_ecr_scan import unique_fields

CHECKS = ["demo_mcp_smoke", "offline_evaluation", "saved_analysis_regression"]


def verify(raw, copilot, provider, consumer):
    expected = {"copilot": copilot, "provider": provider, "consumer": consumer}
    if len(raw) > 4096 or not all(re.fullmatch("[0-9a-f]{40}", sha) for sha in expected.values()):
        raise ValueError
    record = json.loads(raw, object_pairs_hook=unique_fields)
    if (
        type(record["schema_version"]) is not int
        or record["schema_version"] != 1
        or record["commits"] != expected
        or not isinstance(record["passed"], list)
        or sorted(record["passed"]) != CHECKS
    ):
        raise ValueError


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("copilot", "provider", "consumer"):
        parser.add_argument(name)
    args = parser.parse_args()
    try:
        verify(sys.stdin.buffer.read(4097), **vars(args))
    except (ValueError, TypeError, KeyError, OSError, RecursionError):
        parser.error("Incomplete or mismatched rehearsal receipt")
    print("All three revisions and rehearsal checks match.")
