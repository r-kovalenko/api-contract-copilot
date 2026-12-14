"""Verify a main-branch GHCR publication against the smoke container's image ID."""

import json
import os
import re
import subprocess
from pathlib import Path

DIGEST = r"sha256:[0-9a-f]{64}"


def docker(*args):
    return subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True, timeout=120
    ).stdout.strip()


def verify(env, command=docker):
    if env["GITHUB_EVENT_NAME"] != "push" or env["GITHUB_REF"] != "refs/heads/main":
        raise ValueError("Expected a main push")
    component = env["CONTEXT"]
    sha = env["GITHUB_SHA"]
    repository = env["GITHUB_REPOSITORY"].lower()
    if (
        component not in ("backend", "frontend")
        or not re.fullmatch("[0-9a-f]{40}", sha)
        or not re.fullmatch(r"[a-z0-9-]+/[a-z0-9_.-]+", repository)
    ):
        raise ValueError("Invalid publication identity")
    name = f"ghcr.io/{repository}-{component}"
    tag = f"{name}:{sha}"
    if env["IMAGE"] != tag:
        raise ValueError("Unexpected publication tag")

    tested = env["TESTED_IMAGE_ID"]
    if not re.fullmatch(DIGEST, tested):
        raise ValueError("Missing smoke image identity")
    command("pull", tag)
    refs = json.loads(
        command("image", "inspect", "--format", "{{json .RepoDigests}}", tag)
    )
    if not isinstance(refs, list):
        raise TypeError("Missing registry digests")
    matches = [ref for ref in refs if re.fullmatch(re.escape(name) + "@" + DIGEST, ref)]
    if len(matches) != 1:
        raise ValueError("Expected one matching registry digest")
    reference = matches[0]
    command("pull", reference)
    if command("image", "inspect", "--format", "{{.Id}}", reference) != tested:
        raise ValueError("Published image differs from the smoke-tested image")
    return {
        "schema_version": 1,
        "commit": sha,
        "component": component,
        "image": reference,
        "tested_image_id": tested,
        "run_id": int(env["GITHUB_RUN_ID"]),
        "attempt": int(env["GITHUB_RUN_ATTEMPT"]),
    }


if __name__ == "__main__":
    record = verify(os.environ)
    Path("publication.json").write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8"
    )
