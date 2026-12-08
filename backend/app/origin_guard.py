"""CSRF boundary for deployed browser mutations; not authentication."""

import os
import re

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.deployment import deployed


class OriginGuard:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.origin: bytes | None = None
        if deployed():
            origin = os.environ.get("COPILOT_PUBLIC_ORIGIN", "")
            # A canonical HTTPS DNS origin, no credentials/path/query/port aliases.
            if (
                not re.fullmatch(
                    r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
                    r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?",
                    origin,
                )
                or len(origin) > 261
            ):
                raise ValueError("Configure COPILOT_PUBLIC_ORIGIN as a canonical HTTPS origin")
            self.origin = origin.encode("ascii")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            self.origin is not None
            and scope["type"] == "http"
            and scope["method"] not in {"GET", "HEAD", "OPTIONS"}
        ):
            origins = [value for key, value in scope["headers"] if key.lower() == b"origin"]
            if origins != [self.origin]:
                await JSONResponse({"detail": "Request origin is not allowed"}, 403)(
                    scope, receive, send
                )
                return
        await self.app(scope, receive, send)
