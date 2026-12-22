"""Check an extracted handover against the original GitHub review summary."""

import argparse
import hashlib
import re
from pathlib import Path


def read_file(path, limit):
    if path.is_symlink() or not path.is_file():
        raise ValueError
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("summary_digest", help="SHA-256 from the original review job summary")
    args = parser.parse_args()
    expected = args.summary_digest
    try:
        if not re.fullmatch("[a-f0-9]{64}", expected):
            raise ValueError
        record = read_file(args.directory / "handover.sha256", 128)
        if record != f"{expected}  handover.md\n".encode("ascii"):
            raise ValueError
        draft = read_file(args.directory / "handover.md", 1024 * 1024)
        if hashlib.sha256(draft).hexdigest() != expected:
            raise ValueError
    except (ValueError, OSError):
        parser.error("Invalid or mismatched handover. Check the original review run.")
    print("Draft matches the supplied review digest. Owner approval is separate.")


if __name__ == "__main__":
    main()
