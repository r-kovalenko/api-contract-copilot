"""Trusted local operator identity. This is not HTTP authentication."""

import os
import re

from fastapi import HTTPException


def current_principal() -> str:
    principal = os.environ.get("COPILOT_LOCAL_PRINCIPAL", "local-operator")
    if re.fullmatch(r"[A-Za-z0-9_.@-]{1,100}", principal) is None:
        raise HTTPException(503, "Local principal configuration is invalid")
    return principal
