"""Draft review notes for a main repository release using local Git history."""

import argparse
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.run(
        ["git", "--no-pager", *args],
        cwd=ROOT,
        timeout=30,
        check=True,
        capture_output=True,
        encoding="utf8",
        errors="replace",
    ).stdout


def draft(base, head, run=git):
    if base == head or not all(re.fullmatch("[a-f0-9]{40}", sha) for sha in (base, head)):
        raise ValueError
    run("merge-base", "--is-ancestor", base, head)
    log = run(
        "log",
        "--no-show-signature",
        "--first-parent",
        "--max-count=501",
        "--format=%h %s",
        f"{base}..{head}",
    )
    entries = log.splitlines()
    if not entries or len(entries) > 500:
        raise ValueError
    url = "https://github.com/r-kovalenko/api-contract-copilot"
    lines = [
        "# Draft release notes",
        "",
        f"[Compare revisions]({url}/compare/{base}...{head})",
        "",
        "## First-parent changes",
        "",
    ]
    lines.extend("    " + " ".join(entry.split()) for entry in entries)
    lines.extend(
        [
            "",
            "## Owner review",
            "",
            "- [ ] Summarize user-visible changes and known limitations.",
            "- [ ] Document migration steps and rollback compatibility.",
            "- [ ] Link the verified handover, demo revisions and staging results.",
        ]
    )
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous")
    parser.add_argument("candidate")
    args = parser.parse_args()
    try:
        print(draft(args.previous, args.candidate))
    except (ValueError, OSError, subprocess.SubprocessError):
        parser.error("Use distinct full commit IDs in ancestry order with 1 to 500 changes.")
