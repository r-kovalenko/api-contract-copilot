"""Inventory locked application dependencies without installing packages."""

import json
import re
from pathlib import Path


def inventory(requirements, lock):
    python = []
    for line in requirements.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([\w.-]+)==([\w.+-]+)(?:\s*;\s*(.+))?", line)
        if not match:
            raise ValueError("Expected pinned runtime dependencies")
        name, version, marker = match.groups()
        python.append(dict(name=name, version=version, marker=marker))
    if lock["lockfileVersion"] != 3:
        raise ValueError("Expected npm lockfile v3")
    npm = []
    for path, item in sorted(lock["packages"].items()):
        if not path or item.get("dev"):
            continue
        npm.append(
            dict(
                name=item.get("name") or path.split("node_modules/")[-1],
                version=item["version"],
                license=item.get("license"),
            )
        )
    return {"python": python, "npm": npm}


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    requirements = (root / "requirements-runtime.txt").read_text(encoding="utf8")
    lock = json.loads((root.parent / "frontend/package-lock.json").read_text(encoding="utf8"))
    print(json.dumps(inventory(requirements, lock), indent=2))
