"""Review one RDS describe-db-snapshots response without making AWS calls."""

import argparse
import json
import re
import sys
from datetime import UTC, datetime, timedelta

from check_ecr_scan import unique_fields


def verify(raw, arn, database, hours, now):
    if (
        len(raw) > 262144
        or hours < 1
        or not database
        or not re.fullmatch(
            r"arn:aws:rds:[a-z]+-[a-z]+-[0-9]+:[0-9]{12}:snapshot:[a-zA-Z0-9:-]+", arn
        )
    ):
        raise ValueError
    report = json.loads(raw, object_pairs_hook=unique_fields)
    rows = report["DBSnapshots"]
    if not isinstance(rows, list) or len(rows) != 1 or "Marker" in report or "NextToken" in report:
        raise ValueError
    row = rows[0]
    if (
        row["DBSnapshotArn"] != arn
        or row["DBInstanceIdentifier"] != database
        or row["Engine"] != "postgres"
        or row["Encrypted"] is not True
        or row["Status"] != "available"
    ):
        raise ValueError
    created = datetime.fromisoformat(row["SnapshotCreateTime"])
    if created.tzinfo is None or not timedelta(0) <= now - created <= timedelta(hours=hours):
        raise ValueError


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arn")
    parser.add_argument("database", help="Source DB instance identifier")
    parser.add_argument("max_age_hours", type=int)
    args = parser.parse_args()
    try:
        verify(
            sys.stdin.buffer.read(262145),
            args.arn,
            args.database,
            args.max_age_hours,
            datetime.now(UTC),
        )
    except (KeyError, TypeError, ValueError, OverflowError, OSError, RecursionError):
        parser.error("Missing, outdated or mismatched recovery evidence")
    print("Snapshot metadata passed. A restore drill is still required.")
