"""Compare two ECR basic scans against staging_preflight.py JSON on stdin."""

import argparse
import json
import re
import sys
from pathlib import Path

from check_ecr_scan import MAX_BYTES, evaluate, unique_fields

COMPONENTS = ("backend", "frontend")


def review(
    candidate: bytes, registry: str, reports: dict[str, Path], max_age_hours: int | None = None
) -> dict:
    if len(candidate) > 4096:
        raise ValueError("Oversized candidate")
    metadata = json.loads(candidate, object_pairs_hook=unique_fields)
    if (
        not re.fullmatch("[0-9a-f]{40}", metadata["commit"])
        or any(type(metadata[k]) is not int or metadata[k] < 1 for k in ("run_id", "attempt"))
        or not isinstance(metadata["images"], dict)
        or set(metadata["images"]) != set(COMPONENTS)
    ):
        raise ValueError("Invalid candidate")
    results = {}
    for component in COMPONENTS:
        image = metadata["images"][component]
        prefix = f"ghcr.io/r-kovalenko/api-contract-copilot-{component}@"
        if not isinstance(image, str) or not image.startswith(prefix):
            raise ValueError("Unexpected image source")
        path = reports[component]
        if not path.is_file():
            raise ValueError("Expected a scan report file")
        with path.open("rb") as stream:
            results[component] = evaluate(
                stream.read(MAX_BYTES + 1), registry, component, image[len(prefix) :], max_age_hours
            )
    return {
        "commit": metadata["commit"],
        "run_id": metadata["run_id"],
        "attempt": metadata["attempt"],
        "scans": results,
        "blocked": any(result["blocked"] for result in results.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry")
    parser.add_argument("--max-age-hours", type=int)
    for component in COMPONENTS:
        parser.add_argument(f"--{component}", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = review(
            sys.stdin.buffer.read(4097),
            args.registry,
            {"backend": args.backend, "frontend": args.frontend},
            args.max_age_hours,
        )
    except (KeyError, TypeError, ValueError, RecursionError, OSError, OverflowError):
        parser.error("Invalid release candidate or incomplete scan pair")
    print(json.dumps(result))
    return int(result["blocked"])


if __name__ == "__main__":
    raise SystemExit(main())
