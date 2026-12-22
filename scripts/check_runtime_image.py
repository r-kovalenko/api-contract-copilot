"""Check final image settings before starting application code."""

import argparse
import json
import re
import subprocess
import sys

FORBIDDEN = {
    "DATABASE_URL",
    "TEST_DATABASE_URL",
    "POSTGRES_PASSWORD",
    "PGPASSWORD",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "GITHUB_TOKEN",
    "GH_TOKEN",
    "REGISTRY_TOKEN",
}


def docker(*args):
    return subprocess.run(
        ["docker", *args], capture_output=True, check=True, text=True, timeout=30
    ).stdout.strip()


def forbidden(name):
    return name.upper().removeprefix("VITE_") in FORBIDDEN


def check(image, command=docker):
    if not image or image.startswith("-"):
        raise ValueError("Invalid local image")
    config = json.loads(
        command("image", "inspect", "--format", "{{json .Config}}", image)
    )
    for field in ("Entrypoint", "Cmd"):
        args = config.get(field)
        if args is None:
            continue
        if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
            raise ValueError("Invalid image startup metadata")
        for arg in args:
            for name in re.findall(r"(?<![\w-])(?:--)?([A-Za-z_][\w-]*)(?=\s*=)", arg):
                if forbidden(name.replace("-", "_")):
                    raise ValueError("Forbidden image startup assignment")
    entries = config["Env"]
    if not isinstance(entries, list) or not config["User"]:
        raise ValueError("Missing environment metadata or explicit runtime user")
    for entry in entries:
        name, separator, _ = entry.partition("=")
        if not separator or not name or forbidden(name):
            raise ValueError("Unexpected or forbidden image environment setting")
    labels = config.get("Labels")
    if labels is not None:
        if not isinstance(labels, dict):
            raise ValueError("Invalid image labels")
        for key, value in labels.items():
            name = key.rsplit(".", 1)[-1].replace("-", "_")
            if not name or forbidden(name) or not isinstance(value, str):
                raise ValueError("Unexpected or forbidden image label")
    uid = command("run", "--rm", "--network", "none", "--entrypoint", "id", image, "-u")
    if not re.fullmatch("[1-9][0-9]*", uid):
        raise ValueError("Expected a non-root image user")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    args = parser.parse_args()
    try:
        check(args.image)
    except (
        ValueError,
        KeyError,
        AttributeError,
        TypeError,
        OSError,
        subprocess.SubprocessError,
    ):
        print("Runtime image metadata or non-root check failed", file=sys.stderr)
        return 1
    print("Runtime image passed credential-name and non-root checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
