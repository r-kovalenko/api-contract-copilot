"""Check proposed staging ECS secret references on stdin, without AWS access."""

import argparse
import json
import re
import sys

from check_ecr_scan import unique_fields


def verify(raw, database_arn):
    if len(raw) > 262144 or not re.fullmatch(
        r"arn:aws:secretsmanager:[a-z]+-[a-z]+-[0-9]+:[0-9]{12}:secret:[A-Za-z0-9/_+=.@-]+",
        database_arn,
    ):
        raise ValueError
    rows = json.loads(raw, object_pairs_hook=unique_fields)["containerDefinitions"]
    if (
        not isinstance(rows, list)
        or len(rows) != 2
        or {r["name"] for r in rows} != {"backend", "frontend"}
    ):
        raise ValueError
    for row in rows:
        expected = (
            [{"name": "DATABASE_URL", "valueFrom": database_arn}]
            if row["name"] == "backend"
            else []
        )
        if row.get("secrets", []) != expected or row.get("environmentFiles", []) != []:
            raise ValueError
        env = row.get("environment", [])
        if not isinstance(env, list):
            raise ValueError
        names = set()
        for item in env:
            name = item["name"].upper()
            if name in names or name.endswith(
                ("_KEY", "_TOKEN", "_SECRET", "_PASSWORD", "DATABASE_URL", "PGPASSWORD")
            ):
                raise ValueError
            names.add(name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database_arn")
    args = parser.parse_args()
    try:
        verify(sys.stdin.buffer.read(262145), args.database_arn)
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError, OSError):
        parser.error("Invalid staging secret wiring")
    print("Offline-model task references the expected database secret.")
