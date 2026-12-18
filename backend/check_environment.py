"""Offline GitHub environment check. Only emit fixed configuration names."""

import os
import re
from collections.abc import Mapping
from pathlib import PurePosixPath
from urllib.parse import parse_qsl, unquote, urlsplit

from app.deployment import valid_openai_model, valid_public_origin


def valid_database_url(value: str) -> bool:
    """Check deployed URL shape offline without installing the database driver."""
    if not value.startswith(("postgresql://", "postgresql+psycopg://")):
        return False
    if re.search(r"[\s\x00-\x1f\x7f#]|%(?![0-9a-fA-F]{2})", value):
        return False
    try:
        url = urlsplit(value)
        if (
            url.netloc.count("@") != 1
            or url.netloc.endswith(":")
            or url.port == 0
            or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", url.hostname or "")
            or not re.fullmatch(r"/[^/]+", url.path)
        ):
            return False
        for field in (url.username, url.password, url.path[1:]):
            decoded = unquote(field or "", errors="strict")
            if not decoded.strip() or "\x00" in decoded:
                return False
        options = parse_qsl(url.query, keep_blank_values=True, strict_parsing=True, errors="strict")
    except ValueError:
        return False
    blocked = {
        "user",
        "password",
        "passfile",
        "dbname",
        "port",
        "host",
        "hostaddr",
        "service",
        "servicefile",
    }
    modes = [v for k, v in options if k == "sslmode"]
    return not any(k in blocked for k, _ in options) and modes in ([], ["verify-full"])


def invalid_settings(env: Mapping[str, str]) -> list[str]:
    errors = []
    target = env.get("TARGET_ENVIRONMENT")
    if target not in ("staging", "production") or env.get("APP_ENV") != target:
        errors.append("APP_ENV")
    if not valid_database_url(env.get("DATABASE_URL", "")):
        errors.append("DATABASE_URL")
    if not valid_public_origin(env.get("COPILOT_PUBLIC_ORIGIN", "")):
        errors.append("COPILOT_PUBLIC_ORIGIN")
    ca = PurePosixPath(env.get("COPILOT_DB_CA_FILE", ""))
    if not ca.is_absolute() or not ca.name or ".." in ca.parts:
        errors.append("COPILOT_DB_CA_FILE")

    provider = env.get("LLM_PROVIDER", "fake")
    live = env.get("LLM_ENABLE_LIVE", "0")
    if provider == "openai":
        if live != "1":
            errors.append("LLM_ENABLE_LIVE")
        if not valid_openai_model(env.get("OPENAI_MODEL", "")):
            errors.append("OPENAI_MODEL")
        if not env.get("OPENAI_API_KEY", "").strip():
            errors.append("OPENAI_API_KEY")
    elif provider != "fake":
        errors.append("LLM_PROVIDER")
    elif live != "0":
        errors.append("LLM_ENABLE_LIVE")
    return errors


def main() -> int:
    errors = invalid_settings(os.environ)
    if errors:
        print("Missing or invalid settings: " + ", ".join(errors))
        return 1
    print("Environment checks passed. Credentials, mounts and connectivity remain unverified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
