import json
from datetime import UTC, datetime

import pytest

from check_restore_snapshot import verify

ARN = "arn:aws:rds:us-east-1:123456789012:snapshot:demo"
NOW = datetime(2026, 1, 2, tzinfo=UTC)
ROW = dict(
    DBSnapshotArn=ARN,
    DBInstanceIdentifier="stage",
    Engine="postgres",
    Encrypted=True,
    Status="available",
    SnapshotCreateTime="2026-01-01T00:00:00Z",
)


def check(rows, **extra):
    verify(json.dumps({"DBSnapshots": rows, **extra}), ARN, "stage", 24, NOW)


def test_age_boundary():
    check([ROW])


@pytest.mark.parametrize(
    "changes",
    [
        {"Encrypted": 1},
        {"Encrypted": False},
        {"Status": "creating"},
        {"DBSnapshotArn": ARN + "2"},
        {"DBInstanceIdentifier": "other"},
        {"Engine": "mysql"},
        {"SnapshotCreateTime": "2026-01-01T00:00:00"},
        {"SnapshotCreateTime": "2025-12-31T23:59:59Z"},
        {"SnapshotCreateTime": "2026-01-02T00:00:01Z"},
    ],
)
def test_invalid_snapshot(changes):
    with pytest.raises(ValueError):
        check([ROW | changes])


@pytest.mark.parametrize(
    "rows,extra",
    [([], {}), ([ROW, ROW], {}), ([ROW], {"Marker": "more"}), ([ROW], {"NextToken": "more"})],
)
def test_incomplete_or_ambiguous(rows, extra):
    with pytest.raises(ValueError):
        check(rows, **extra)
