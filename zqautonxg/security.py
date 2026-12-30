# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Who may use the app.

Opened on the owner's own computer, it needs no password and answers nobody
else. To use it from other devices, the owner sets ZQ_ACCESS_CODE, and every
visitor has to enter that code first.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets
import time
from urllib.parse import urlsplit

from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from zqautonxg.config import Settings

COOKIE = "zq_session"
SESSION_SECONDS = 30 * 24 * 3600
LOCAL_NAMES = {"localhost", "127.0.0.1", "::1"}
OPEN_PATHS = {
    "/", "/ui", "/health", "/readyz", "/version",
    "/api/v1/session", "/api/v1/info", "/metrics",
}  # fmt: skip
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)


class Guard:
    """Decides, for each request, whether it may go through."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._key = secrets.token_bytes(32)
        self._tries: list[float] = []

    def state(self, connection: HTTPConnection) -> str:
        """'open', 'code' (asks for the access code), 'local' or 'preview'."""
        if self.settings.hosted_preview:
            return "preview"
        if self.settings.access_code:
            return "open" if self._valid(connection.cookies.get(COOKIE, "")) else "code"
        return "open" if self._is_local(connection) else "local"

    @staticmethod
    def _is_local(connection: HTTPConnection) -> bool:
        host = urlsplit(f"//{connection.headers.get('host', '')}").hostname or ""
        client = connection.client.host if connection.client else ""
        try:
            nearby = ipaddress.ip_address(client.split("%")[0]).is_loopback
        except ValueError:
            nearby = False
        # A forwarded request came through another server, so it is not local.
        forwarded = connection.headers.get("x-forwarded-for") or connection.headers.get(
            "forwarded"
        )
        return nearby and host in LOCAL_NAMES and not forwarded

    def _sign(self, expires: int) -> str:
        code = hashlib.sha256(self.settings.access_code.encode()).digest()
        return hmac.new(self._key + code, str(expires).encode(), "sha256").hexdigest()

    def _valid(self, cookie: str) -> bool:
        expires, _, signature = cookie.partition(".")
        if not expires.isdigit() or int(expires) < time.time():
            return False
        return hmac.compare_digest(signature, self._sign(int(expires)))

    def sign_in(self, code: str) -> str | None:
        """Return a session for the right code. Wrong guesses are limited."""
        now = time.time()
        self._tries = [moment for moment in self._tries if now - moment < 300]
        if len(self._tries) >= 10:
            raise PermissionError("Too many wrong codes. Wait five minutes and try again.")
        if not hmac.compare_digest(code.encode(), self.settings.access_code.encode()):
            self._tries.append(now)
            return None
        expires = int(now) + SESSION_SECONDS
        return f"{expires}.{self._sign(expires)}"


REFUSALS = {
    "preview": "This is an information page. Get the app on your own computer to use it.",
    "code": "Enter the access code first.",
    "local": "This copy only answers the computer it runs on. To use it from other "
    "devices, its owner has to set an access code.",
}


class GuardMiddleware:
    """Applies the guard and adds protective headers to every answer."""

    def __init__(self, app: ASGIApp, guard: Guard) -> None:
        self.app, self.guard = app, guard

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            if scope["type"] == "lifespan":
                await self.app(scope, receive, send)
            return
        connection = HTTPConnection(scope)
        path, method = scope["path"], scope["method"]
        documentation = path in {"/docs", "/redoc", "/docs/oauth2-redirect"}

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                extra = [
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"x-frame-options", b"DENY"),
                ]
                if not documentation:
                    extra.append((b"content-security-policy", POLICY.encode()))
                if path.startswith("/api/"):
                    extra.append((b"cache-control", b"no-store"))
                elif path.startswith("/ui/"):
                    extra.append((b"cache-control", b"no-cache"))
                message["headers"] = [*message.get("headers", []), *extra]
            await send(message)

        refusal = self._refuse(connection, path, method)
        if refusal is not None:
            await refusal(scope, receive, send_with_headers)
            return
        await self.app(scope, receive, send_with_headers)

    def _refuse(
        self, connection: HTTPConnection, path: str, method: str
    ) -> JSONResponse | None:
        if path in OPEN_PATHS or path.startswith("/ui/"):
            allowed = True
        elif path.startswith("/api/v1/hooks/"):
            # The long private link is the key here, but only where others are let in.
            state = self.guard.state(connection)
            return None if state in {"open", "code"} else self._no(state)
        else:
            state = self.guard.state(connection)
            if state != "open":
                return self._no(state)
            allowed = True
        # Other websites must not be able to press buttons in this app.
        if allowed and method not in {"GET", "HEAD", "OPTIONS"}:
            origin = connection.headers.get("origin")
            foreign = origin and urlsplit(origin).netloc != connection.headers.get("host")
            if foreign or connection.headers.get("x-zq-request") != "1":
                return JSONResponse(
                    {"detail": "This request did not come from the app itself."}, 403
                )
        return None

    @staticmethod
    def _no(state: str) -> JSONResponse:
        status = 401 if state == "code" else 403
        return JSONResponse({"detail": REFUSALS[state], "state": state}, status)
