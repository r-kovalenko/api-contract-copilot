"""Explicit runtime mode; unknown values must never silently disable safeguards."""

import os
import re


def valid_public_origin(origin: str) -> bool:
    return len(origin) <= 261 and bool(
        re.fullmatch(
            r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
            r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?",
            origin,
        )
    )


def valid_openai_model(model: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,99}", model))


def deployed() -> bool:
    mode = os.environ.get("APP_ENV", "local")
    if mode not in {"local", "staging", "production"}:
        raise ValueError("APP_ENV must be local, staging or production")
    return mode != "local"


def valid_database_host(host: str | None) -> bool:
    return (
        bool(host)
        and len(host) <= 253
        and all(
            re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
            for label in host.split(".")
        )
    )
