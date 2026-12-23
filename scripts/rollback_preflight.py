"""Compare a proposed rollback publication with a newer main release. Read only."""

import argparse
import json
import subprocess

from staging_preflight import REPO, gh, preflight, read_evidence


def migration_signal(files):
    """Report only a bounded signal, never remote filenames or patches."""
    if not isinstance(files, list) or not files:
        return "unknown"
    incomplete = len(files) >= 300
    for entry in files:
        if not isinstance(entry, dict):
            incomplete = True
            continue
        paths = [entry.get("filename")]
        if entry.get("status") == "renamed" or "previous_filename" in entry:
            paths.append(entry.get("previous_filename"))
        for path in paths:
            if not isinstance(path, str) or not path:
                incomplete = True
            elif path.startswith("backend/alembic/") or path == "backend/alembic.ini":
                return "changed"
    return "unknown" if incomplete else "none_observed"


def review(current_run, current_sha, target_run, target_sha, invoke=gh):
    if current_run == target_run or current_sha == target_sha:
        raise ValueError("Select two distinct publications")
    current = preflight(current_run, current_sha, invoke)
    target = preflight(target_run, target_sha, invoke)
    comparison = read_evidence(
        invoke(
            "api",
            "--hostname",
            "github.com",
            f"repos/{REPO}/compare/{target_sha}...{current_sha}?per_page=1",
        )
    )
    if (
        comparison["status"] != "ahead"
        or type(comparison["ahead_by"]) is not int
        or comparison["ahead_by"] <= 0
        or type(comparison["behind_by"]) is not int
        or comparison["behind_by"] != 0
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
        "commits_to_roll_back": comparison["ahead_by"],
        "migration_changes": migration_signal(comparison.get("files")),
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
