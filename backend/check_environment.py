"""Offline GitHub environment check. Only emit fixed configuration names."""

import os
from collections.abc import Mapping
from pathlib import PurePosixPath

from app.deployment import valid_openai_model, valid_public_origin


def invalid_settings(env: Mapping[str, str]) -> list[str]:
    errors = []
    target = env.get("TARGET_ENVIRONMENT")
    if target not in ("staging", "production") or env.get("APP_ENV") != target:
        errors.append("APP_ENV")
    if not env.get("DATABASE_URL", "").strip():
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
