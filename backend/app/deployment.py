"""Explicit runtime mode; unknown values must never silently disable safeguards."""

import os


def deployed() -> bool:
    mode = os.environ.get("APP_ENV", "local")
    if mode not in {"local", "staging", "production"}:
        raise ValueError("APP_ENV must be local, staging or production")
    return mode != "local"
