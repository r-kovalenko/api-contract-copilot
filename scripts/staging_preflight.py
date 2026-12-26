"""Read-only check of a Copilot CI publication pair before staging review."""

import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path

from verify_publication import DIGEST

REPO = "r-kovalenko/api-contract-copilot"


def read_evidence(raw):
    def unique_fields(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate evidence field")
            result[key] = value
        return result

    return json.loads(raw, object_pairs_hook=unique_fields)


def gh(*args):
    return subprocess.run(
        ["gh", *args], capture_output=True, check=True, timeout=60, text=True
    ).stdout


def check_run(run_id, commit, invoke=gh):
    if run_id <= 0 or not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Expected a positive run ID and full commit SHA")
    endpoint = f"repos/{REPO}/actions/runs/{run_id}"

    run = read_evidence(invoke("api", "--hostname", "github.com", endpoint))
    expected = {
        "id": run_id,
        "path": ".github/workflows/ci.yml",
        "event": "push",
        "head_branch": "main",
        "head_sha": commit,
        "status": "completed",
        "conclusion": "success",
    }
    if not isinstance(run, dict) or any(run.get(k) != v for k, v in expected.items()):
        raise ValueError("Expected successful main CI for this commit")
    attempt = run["run_attempt"]
    if (
        type(run["id"]) is not int
        or run["head_repository"]["full_name"] != REPO
        or type(attempt) is not int
        or attempt < 1
    ):
        raise ValueError("Invalid source or attempt")
    return attempt


def preflight(run_id, commit, invoke=gh):
    attempt = check_run(run_id, commit, invoke)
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
            record = read_evidence(path.read_bytes())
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
    if check_run(run_id, commit, invoke) != attempt:
        raise ValueError("Run changed during verification")
    return {"commit": commit, "run_id": run_id, "attempt": attempt, "images": images}


EVIDENCE = (
    "Offline retrieval and contract evaluation",
    "Checkout reviewed provider demo",
    "Checkout reviewed consumer demo",
    "Test pinned MCP demos and full Python suite",
    "Browser project walkthrough with PostgreSQL",
)


PUBLICATION_STEPS = (
    "Publish tested image",
    "Verify published digest against smoke-tested image",
)

JOB_EVIDENCE = {
    "Python tests": EVIDENCE,
    "Frontend tests and build": (),
    "AWS validation (foundation)": (
        "Test security boundaries with mocked AWS (no credentials or resources)",
    ),
    "AWS validation (state-bootstrap)": (
        "Test security boundaries with mocked AWS (no credentials or resources)",
    ),
    "Security / Secret scan": ("Scan history without exposing matched values",),
    "Security / Python security": ("Audit all locked Python dependencies",),
    "Security / Frontend dependency audit": (
        "Audit frontend dependencies with expiring development exception",
    ),
    # CodeQL step names contain the action revision. Link the stable job instead.
    "Security / CodeQL (python)": (),
    "Security / CodeQL (javascript-typescript)": (),
    "Container (backend)": (
        "Check runtime user and baked-in credential names",
        "Verify staging startup rejects missing runtime configuration",
        "Verify PostgreSQL restore and backend configuration rollback",
        *PUBLICATION_STEPS,
    ),
    "Container (frontend)": (
        "Check runtime user and baked-in credential names",
        "Smoke test staging proxy with synthetic same-task upstream",
        *PUBLICATION_STEPS,
    ),
}


def demo_links(sha, invoke):
    """Read the selected commit's fixed CI checkout blocks without executing it."""
    workflow = invoke(
        "api",
        "--hostname",
        "github.com",
        "-H",
        "Accept: application/vnd.github.raw+json",
        f"repos/{REPO}/contents/.github/workflows/ci.yml?ref={sha}",
    )
    links = []
    for demo in ("provider", "consumer"):
        repo = f"r-kovalenko/api-{demo}-demo"
        heading = f"      - name: Checkout reviewed {demo} demo"
        block = (
            re.escape(heading) + r"\n"
            r"        uses: actions/checkout@[a-f0-9]{40}(?: +#[^\n]*)?\n"
            r"        with:\n"
            rf"          repository: {re.escape(repo)}\n"
            r"          ref: ([a-f0-9]{40})\n"
            rf"          path: \.ci-demos/{demo}\n"
            r"          persist-credentials: false\n(?=      - )"
        )
        matches = re.findall("^" + block, workflow, re.MULTILINE)
        if len(matches) != 1 or workflow.splitlines().count(heading) != 1:
            raise ValueError("Missing or ambiguous pinned demo checkout")
        revision = matches[0]
        links.append(
            f"- [{demo} {revision}](https://github.com/{repo}/commit/{revision})"
        )
    return links


def handover(result, invoke=gh):
    """Generate a draft from verified publication metadata and fixed evidence labels."""
    run_id, attempt, sha = result["run_id"], result["attempt"], result["commit"]
    run = f"actions/runs/{run_id}"
    endpoint = f"repos/{REPO}/{run}/attempts/{attempt}/jobs?per_page=100"
    data = read_evidence(invoke("api", "--hostname", "github.com", endpoint))
    jobs = data["jobs"]
    if type(data["total_count"]) is not int or len(jobs) != data["total_count"]:
        raise ValueError("Incomplete job list")
    base = f"https://github.com/{REPO}"
    lines = [
        "# Release handover",
        "",
        "**Draft. Staging and owner approval pending.**",
        "",
        f"[Commit {sha}]({base}/commit/{sha}) | [Main CI attempt {attempt}]({base}/{run}/attempts/{attempt})",
        "",
    ]
    lines.extend(["## Demo revisions pinned in CI", "", *demo_links(sha, invoke), ""])
    lines.append("## CI evidence and local rehearsals")
    for name, labels in JOB_EVIDENCE.items():
        matches = [job for job in jobs if job["name"] == name]
        if len(matches) != 1:
            raise ValueError("Missing or ambiguous evidence job")
        job = matches[0]
        if (
            job["conclusion"] != "success"
            or job["head_sha"] != sha
            or type(job["run_id"]) is not int
            or job["run_id"] != run_id
            or type(job["id"]) is not int
            or job["id"] <= 0
        ):
            raise ValueError("Evidence job does not match the release")
        if not labels:
            lines.append(f"- [{name}]({base}/{run}/job/{job['id']})")
        previous = 0
        for label in labels:
            steps = [step for step in job["steps"] if step["name"] == label]
            if len(steps) != 1 or steps[0]["conclusion"] != "success":
                raise ValueError("Missing successful evidence step")
            number = steps[0]["number"]
            if type(number) is not int or number <= 0:
                raise ValueError("Invalid step number")
            if label in PUBLICATION_STEPS and number <= previous:
                raise ValueError("Publication steps out of order")
            previous = max(previous, number)
            lines.append(
                f"- [{name} - {label}]({base}/{run}/job/{job['id']}#step:{number}:1)"
            )
    for component in ("backend", "frontend"):
        lines.append(f"- {component} `{result['images'][component]}`")
    lines.extend(
        [
            "",
            "## Required review",
            "",
            "- [ ] Confirm #18, #19 and #68 are complete across all three repositories.",
            f"- [ ] Attach sanitized [trace evidence]({base}/blob/{sha}/docs/tracing.md) and evaluation results.",
            "- [ ] Record dependency findings, exceptions with owners and expiry, and license decision #21.",
            "- [ ] Record staging task revision, ECR digests, migration revision and authenticated smoke results.",
            "- [ ] Attach rollback target and drill results, restore timing and data verification.",
            f"- [ ] Confirm [credential rotation]({base}/blob/{sha}/docs/secrets.md#local-development-and-rotation) and operator ownership.",
            "- [ ] Record remaining risks and explicit owner acceptance with date.",
            "",
            "Keep secrets, raw traces and personal data out of this record.",
        ]
    )
    if check_run(run_id, sha, invoke) != attempt:
        raise ValueError("Run changed during handover")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id", type=int)
    parser.add_argument("commit")
    parser.add_argument(
        "--handover", action="store_true", help="Emit a draft Markdown release record"
    )
    args = parser.parse_args()
    try:
        result = preflight(args.run_id, args.commit)
        output = handover(result) if args.handover else json.dumps(result, indent=2)
    except (OSError, subprocess.SubprocessError):
        parser.error(
            "Cannot read CI evidence. Check gh authentication and artifact availability."
        )
    except (KeyError, ValueError, TypeError, RecursionError):
        parser.error(
            "Invalid or inconsistent evidence. Check the commit and successful main run."
        )
    print(output)


if __name__ == "__main__":
    main()
