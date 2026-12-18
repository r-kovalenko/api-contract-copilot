"""Compare a proposed rollback publication with a newer main release. Read only."""

import argparse
import json
import subprocess

from staging_preflight import REPO, gh, preflight


def review(current_run, current_sha, target_run, target_sha, invoke=gh):
    if current_run == target_run or current_sha == target_sha:
        raise ValueError("Select two distinct publications")
    current = preflight(current_run, current_sha, invoke)
    target = preflight(target_run, target_sha, invoke)
    comparison = json.loads(
        invoke(
            "api",
            "--hostname",
            "github.com",
            f"repos/{REPO}/compare/{target_sha}...{current_sha}?per_page=1",
        )
    )
    if (
        comparison["status"] != "ahead"
        or comparison["base_commit"]["sha"] != target_sha
        or comparison["merge_base_commit"]["sha"] != target_sha
    ):
        raise ValueError("Rollback must be an ancestor of the current release")
    changed = [
        name
        for name in ("backend", "frontend")
        if current["images"][name] != target["images"][name]
    ]
    if not changed:
        raise ValueError("No image change")
    return {
        "current": current,
        "rollback_candidate": target,
        "changed_components": changed,
        "requires_operator_review": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("current_run", type=int)
    parser.add_argument("current_sha")
    parser.add_argument("target_run", type=int)
    parser.add_argument("target_sha")
    args = parser.parse_args()
    try:
        result = review(**vars(args))
    except (OSError, subprocess.SubprocessError):
        parser.error(
            "Cannot read GitHub evidence. Check gh access and artifact retention."
        )
    except (ValueError, KeyError, TypeError, RecursionError):
        parser.error(
            "Expected verified main releases, an ancestor target and changed images."
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
