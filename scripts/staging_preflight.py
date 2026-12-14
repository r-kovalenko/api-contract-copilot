"""Read-only check of a Copilot CI publication pair before staging review."""

import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path

from verify_publication import DIGEST

REPO = "r-kovalenko/api-contract-copilot"


def gh(*args):
    return subprocess.run(
        ["gh", *args], capture_output=True, check=True, timeout=60, text=True
    ).stdout


def preflight(run_id, commit, invoke=gh):
    if run_id <= 0 or not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Expected a positive run ID and full commit SHA")
    endpoint = f"repos/{REPO}/actions/runs/{run_id}"

    def check_run():
        run = json.loads(invoke("api", "--hostname", "github.com", endpoint))
        expected = {
            "id": run_id,
            "path": ".github/workflows/ci.yml",
            "event": "push",
            "head_branch": "main",
            "head_sha": commit,
            "status": "completed",
            "conclusion": "success",
        }
        if not isinstance(run, dict) or any(
            run.get(k) != v for k, v in expected.items()
        ):
            raise ValueError("Expected successful main CI for this commit")
        attempt = run["run_attempt"]
        if (
            run["head_repository"]["full_name"] != REPO
            or type(attempt) is not int
            or attempt < 1
        ):
            raise ValueError("Invalid source or attempt")
        return attempt

    attempt = check_run()
    images = {}
    for component in ("backend", "frontend"):
        with tempfile.TemporaryDirectory() as directory:
            invoke(
                "run",
                "download",
                str(run_id),
                "--repo",
                f"github.com/{REPO}",
                "--name",
                f"publication-{component}-{attempt}",
                "--dir",
                directory,
            )
            path = Path(directory) / "publication.json"
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
                raise ValueError("Invalid publication file")
            record = json.loads(path.read_bytes())
        expected = {
            "schema_version": 1,
            "attempt": attempt,
            "run_id": run_id,
            "commit": commit,
            "component": component,
        }
        if not isinstance(record, dict) or any(
            type(record.get(k)) is not type(v) or record[k] != v
            for k, v in expected.items()
        ):
            raise ValueError("Publication does not match the run")
        prefix = f"ghcr.io/{REPO}-{component}@"
        if not re.fullmatch(
            re.escape(prefix) + DIGEST, record["image"]
        ) or not re.fullmatch(DIGEST, record["tested_image_id"]):
            raise ValueError("Invalid image identity")
        images[component] = record["image"]
    if check_run() != attempt:
        raise ValueError("Run changed during verification")
    return {"commit": commit, "run_id": run_id, "attempt": attempt, "images": images}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id", type=int)
    parser.add_argument("commit")
    args = parser.parse_args()
    try:
        result = preflight(args.run_id, args.commit)
    except (OSError, subprocess.SubprocessError):
        parser.error(
            "Cannot read CI evidence. Check gh authentication and artifact availability."
        )
    except (KeyError, ValueError, TypeError, RecursionError):
        parser.error(
            "Invalid or inconsistent evidence. Check the commit and successful main run."
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
