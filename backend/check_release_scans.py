"""Compare two ECR basic scans against staging_preflight.py JSON on stdin."""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from check_ecr_scan import LEVELS, MAX_BYTES, evaluate, require_fresh, unique_fields

COMPONENTS = ("backend", "frontend")


def fetch_scan(registry: str, region: str, component: str, digest: str) -> bytes:
    with tempfile.TemporaryFile() as output:
        subprocess.run(
            [
                "aws",
                "ecr",
                "describe-image-scan-findings",
                "--region",
                region,
                "--registry-id",
                registry,
                "--repository-name",
                f"api-contract-copilot-staging/{component}",
                "--image-id",
                f"imageDigest={digest}",
                "--output",
                "json",
                "--no-cli-pager",
                "--no-cli-auto-prompt",
            ],
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.DEVNULL,
            timeout=60,
            check=True,
        )
        output.seek(0)
        return output.read(MAX_BYTES + 1)


def review(
    candidate: bytes,
    registry: str,
    reports: dict[str, Path] | None,
    max_age_hours: int | None = None,
    *,
    region: str | None = None,
) -> dict:
    if len(candidate) > 4096 or not re.fullmatch(r"[0-9]{12}", registry):
        raise ValueError("Invalid registry or oversized candidate")
    if region is not None:
        if reports is not None or not re.fullmatch(
            r"(us|eu|ap|sa|ca|me|af|il|mx)-[a-z]+-[0-9]+", region
        ):
            raise ValueError("Expected a single source and commercial region")
        if max_age_hours is None or max_age_hours <= 0:
            raise ValueError("Live review requires an explicit age limit")
    elif reports is None:
        raise ValueError("Missing scan reports")
    metadata = json.loads(candidate, object_pairs_hook=unique_fields)
    if (
        not re.fullmatch("[0-9a-f]{40}", metadata["commit"])
        or any(type(metadata[k]) is not int or metadata[k] < 1 for k in ("run_id", "attempt"))
        or not isinstance(metadata["images"], dict)
        or set(metadata["images"]) != set(COMPONENTS)
    ):
        raise ValueError("Invalid candidate")
    digests = {}
    for component in COMPONENTS:
        image = metadata["images"][component]
        prefix = f"ghcr.io/r-kovalenko/api-contract-copilot-{component}@"
        if not isinstance(image, str) or not re.fullmatch(
            re.escape(prefix) + "sha256:[a-f0-9]{64}", image
        ):
            raise ValueError("Unexpected image source")
        digests[component] = image[len(prefix) :]
    results = {}
    for component, digest in digests.items():
        if region is not None:
            raw = fetch_scan(registry, region, component, digest)
        else:
            path = reports[component]
            if not path.is_file():
                raise ValueError("Expected a scan report file")
            with path.open("rb") as stream:
                raw = stream.read(MAX_BYTES + 1)
        results[component] = evaluate(raw, registry, component, digest, max_age_hours)
    if max_age_hours is not None:
        # Fetching the second scan can consume the first scan's remaining lifetime.
        # Recheck only normalized timestamps, without retaining two raw reports.
        decision_time = datetime.now(UTC)
        for result in results.values():
            result["verified_times"] = require_fresh(
                result["verified_times"], max_age_hours, decision_time
            )
    return {
        "commit": metadata["commit"],
        "run_id": metadata["run_id"],
        "attempt": metadata["attempt"],
        "scans": results,
        "severity_totals": {
            level: sum(scan["counts"][level] for scan in results.values()) for level in LEVELS
        },
        "blocked_components": [name for name, scan in results.items() if scan["blocked"]],
        "blocked": any(result["blocked"] for result in results.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry")
    parser.add_argument("--max-age-hours", type=int)
    parser.add_argument("--region", help="Fetch both reports with AWS CLI v2 instead of files")
    for component in COMPONENTS:
        parser.add_argument(f"--{component}", type=Path)
    args = parser.parse_args()
    files = {"backend": args.backend, "frontend": args.frontend}
    if args.region is not None:
        if any(files.values()) or not args.max_age_hours or args.max_age_hours < 1:
            parser.error("--region requires positive --max-age-hours and no report files")
    elif not all(files.values()):
        parser.error("Provide both report files or use --region with --max-age-hours")
    try:
        result = review(
            sys.stdin.buffer.read(4097),
            args.registry,
            files if args.region is None else None,
            args.max_age_hours,
            region=args.region,
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        parser.error("Scan retrieval failed. Check report paths or AWS CLI access and scan status.")
    except (KeyError, TypeError, ValueError, RecursionError, OSError, OverflowError):
        parser.error("Invalid release candidate or incomplete scan pair")
    print(json.dumps(result))
    return int(result["blocked"])


if __name__ == "__main__":
    raise SystemExit(main())
