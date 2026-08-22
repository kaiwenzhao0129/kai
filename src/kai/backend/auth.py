"""Shared-token authentication.

Deliberately the simplest thing that is actually secure for one user with one
machine: a secret in an `Authorization: Bearer` header, compared in constant
time. No sessions, no users, no expiry - none of which this deployment has any
use for, and each of which is a thing to get wrong.

What it does provide is the property that matters once tools exist: reaching the
port is no longer the same as being allowed to use it.

`/health` is exempt so a supervisor can poll liveness without holding the
secret. It reveals a version string and nothing else.
"""

from __future__ import annotations

import secrets

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from kai.config import BackendConfig
from kai.logging import get_logger

log = get_logger(__name__)

OPEN_PATHS = frozenset({"/health"})
SCHEME = "Bearer "


def _supplied_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.startswith(SCHEME):
        return header[len(SCHEME) :].strip()
    return None


class AuthMiddleware(BaseHTTPMiddleware):
    """Rejects unauthenticated requests before a route ever sees them.

    Middleware rather than a per-route dependency on purpose: a dependency has
    to be remembered on every new endpoint, and the one someone forgets is the
    one that matters.
    """

    def __init__(self, app: FastAPI, token: str) -> None:
        super().__init__(app)
        self._token = token

    async def dispatch(self, request: Request, call_next):
        if request.url.path in OPEN_PATHS:
            return await call_next(request)

        supplied = _supplied_token(request)
        # compare_digest, not ==, so a wrong token cannot be narrowed down by
        # timing how long the rejection took.
        if supplied is None or not secrets.compare_digest(supplied, self._token):
            log.warning(
                "rejected unauthenticated %s %s from %s",
                request.method,
                request.url.path,
                request.client.host if request.client else "unknown",
            )
            return JSONResponse(
                status_code=401,
                content={
                    "error": "AuthenticationError",
                    "detail": "missing or invalid credentials",
                    "hint": "Send Authorization: Bearer <KAI_AUTH_TOKEN>.",
                },
                headers={"WWW-Authenticate": "Bearer"},
            )
        return await call_next(request)


def install_auth(app: FastAPI, config: BackendConfig) -> None:
    """Attach authentication if a token is configured."""
    if not config.requires_auth:
        log.info(
            "no KAI_AUTH_TOKEN set; the API is open to anything that can reach %s",
            config.url,
        )
        return
    assert config.auth_token is not None
    app.add_middleware(AuthMiddleware, token=config.auth_token)
    log.info("authentication enabled")
