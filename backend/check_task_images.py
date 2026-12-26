"""Compare a proposed ECS task definition on stdin with verified publication JSON."""

import argparse
import json
import re
import sys
from pathlib import Path

from check_ecr_scan import unique_fields


def verify(candidate, task, account, region, *, render=False):
    if not re.fullmatch(r"[0-9]{12}", account) or not re.fullmatch(
        r"(us|eu|ap|sa|ca|me|af|il|mx)-[a-z]+-[0-9]+", region
    ):
        raise ValueError
    if len(candidate) > 4096 or len(task) > 262144:
        raise ValueError
    images = json.loads(candidate, object_pairs_hook=unique_fields)["images"]
    document = json.loads(task, object_pairs_hook=unique_fields)
    containers = document["containerDefinitions"]
    if not isinstance(images, dict) or set(images) != {"backend", "frontend"}:
        raise ValueError
    if not isinstance(containers, list) or len(containers) != 2:
        raise ValueError
    proposed = {c["name"]: c["image"] for c in containers}
    if proposed.keys() != images.keys():
        raise ValueError
    for name, source in images.items():
        prefix = f"ghcr.io/r-kovalenko/api-contract-copilot-{name}@"
        if not re.fullmatch(re.escape(prefix) + "sha256:[a-f0-9]{64}", source):
            raise ValueError
        registry = f"{account}.dkr.ecr.{region}.amazonaws.com"
        expected = f"{registry}/api-contract-copilot-staging/{name}@{source[len(prefix) :]}"
        if render:
            if proposed[name] != f"{name.upper()}_ECR_DIGEST_URI":
                raise ValueError
            next(c for c in containers if c["name"] == name)["image"] = expected
        elif proposed[name] != expected:
            raise ValueError

    if render:
        payload = json.dumps(document, indent=2, allow_nan=False) + "\n"
        verify(candidate, payload, account, region)
        return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("account")
    parser.add_argument("region")
    parser.add_argument("--render", type=Path, help="Fill image placeholders in a new task file")
    args = parser.parse_args()
    try:
        with args.candidate.open("rb") as stream:
            payload = verify(
                stream.read(4097),
                sys.stdin.buffer.read(262145),
                args.account,
                args.region,
                render=args.render is not None,
            )
        if args.render:
            with args.render.open("x", encoding="utf8") as output:
                output.write(payload)
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        parser.error("Invalid candidate or mismatched ECS image pair")
    print("Both task images match the supplied publication digests.")
