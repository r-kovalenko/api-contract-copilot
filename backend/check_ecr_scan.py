"""Offline policy for a complete AWS ECR basic scan of one staging image."""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta

MAX_BYTES = 16 * 1024 * 1024
LEVELS = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFORMATIONAL", "UNDEFINED")


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate report field")
        result[key] = value
    return result


def require_fresh(scan: dict, hours: int, now: datetime) -> dict[str, str]:
    if hours <= 0:
        raise ValueError("Expected a positive review window")
    limit = timedelta(hours=hours)
    verified = {"checkedAt": now.astimezone(UTC).isoformat()}
    for field in ("imageScanCompletedAt", "vulnerabilitySourceUpdatedAt"):
        value = scan[field]
        if type(value) in (int, float):
            timestamp = datetime.fromtimestamp(value, UTC)
        elif isinstance(value, str):
            timestamp = datetime.fromisoformat(value)
        else:
            raise ValueError("Invalid scan timestamp")
        if timestamp.tzinfo is None or not timedelta(0) <= now - timestamp <= limit:
            raise ValueError("Scan evidence outside review window")
        verified[field] = timestamp.astimezone(UTC).isoformat()
    return verified


def evaluate(
    raw: bytes, registry: str, component: str, digest: str, max_age_hours: int | None = None
) -> dict:
    if (
        len(raw) > MAX_BYTES
        or not re.fullmatch(r"[0-9]{12}", registry)
        or component not in ("backend", "frontend")
        or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest)
    ):
        raise ValueError("Invalid input")
    report = json.loads(raw, object_pairs_hook=unique_fields)
    if (
        report["registryId"] != registry
        or report["repositoryName"] != f"api-contract-copilot-staging/{component}"
        or report["imageId"]["imageDigest"] != digest
        or report["imageScanStatus"]["status"] != "COMPLETE"
        or report.get("nextToken") is not None
        or report.get("NextToken") is not None
    ):
        raise ValueError("Incomplete or mismatched scan")
    scan = report["imageScanFindings"]
    times = None
    if max_age_hours is not None:
        times = require_fresh(scan, max_age_hours, datetime.now(UTC))
    counts = scan["findingSeverityCounts"]
    findings = scan["findings"]
    if (
        scan.get("enhancedFindings", []) != []
        or not isinstance(findings, list)
        or not isinstance(counts, dict)
        or any(k not in LEVELS or type(v) is not int or v < 0 for k, v in counts.items())
    ):
        raise ValueError("Invalid basic scan")
    observed = Counter(item["severity"] for item in findings)
    if observed != Counter(counts):
        raise ValueError("Finding totals differ")
    return {
        "max_age_hours": max_age_hours,
        "verified_times": times,
        "component": component,
        "digest": digest,
        "counts": {level: observed[level] for level in LEVELS},
        "blocked": bool(observed["HIGH"] or observed["CRITICAL"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry")
    parser.add_argument("component", choices=("backend", "frontend"))
    parser.add_argument("digest")
    parser.add_argument("--max-age-hours", type=int)
    args = parser.parse_args()
    try:
        result = evaluate(
            sys.stdin.buffer.read(MAX_BYTES + 1),
            args.registry,
            args.component,
            args.digest,
            args.max_age_hours,
        )
    except (KeyError, TypeError, ValueError, RecursionError, OSError, OverflowError):
        parser.error("Missing, inconsistent or unsupported ECR basic scan evidence")
    print(json.dumps(result))
    return int(result["blocked"])


if __name__ == "__main__":
    raise SystemExit(main())
