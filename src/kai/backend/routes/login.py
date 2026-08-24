"""Signing a browser in, and out.

Three endpoints, all exempt from the middleware because they are how a browser
comes to hold a credential in the first place. They are the only place in Kai
that reads a submitted token, and they hand the comparison straight to
`kai.backend.auth` rather than doing it here - one module decides what a
credential is worth.
"""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from kai.backend.auth import COOKIE_MAX_AGE, COOKIE_NAME, cookie_value
from kai.backend.deps import ConfigDep, PersonalityDep
from kai.diary.page import login as login_page
from kai.logging import get_logger

router = APIRouter(tags=["auth"])

log = get_logger(__name__)


@router.get("/login", response_class=HTMLResponse, summary="Sign in to the diary")
def form(
    config: ConfigDep, personality: PersonalityDep, failed: bool = False
) -> Response:
    """The form. Redirects straight through when no token is configured.

    A loopback deployment has no secret to ask for, and presenting a login box
    that accepts anything would be theatre.
    """
    if not config.backend.requires_auth:
        return RedirectResponse("/diary", status_code=303)
    return HTMLResponse(login_page(personality.profile.name, failed=failed))


@router.post("/login", summary="Exchange the token for a cookie")
def submit(
    request: Request,
    config: ConfigDep,
    token: str = Form(...),
) -> Response:
    """Set the cookie, or show the form again.

    The token arrives in a form body and leaves in an HMAC. Neither the token
    nor anything that can be replayed as a Bearer header is written to the
    browser - see the module docstring in `kai.backend.auth`.
    """
    expected = config.backend.auth_token
    if expected is None:
        return RedirectResponse("/diary", status_code=303)

    if not secrets.compare_digest(token, expected):
        log.warning(
            "failed diary sign-in from %s",
            request.client.host if request.client else "unknown",
        )
        # 303 rather than rendering here, so a refresh does not re-submit the
        # attempt and the wrong token does not sit in the browser's form state.
        return RedirectResponse("/login?failed=1", status_code=303)

    response = RedirectResponse("/diary", status_code=303)
    response.set_cookie(
        COOKIE_NAME,
        cookie_value(expected),
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="strict",
        path="/",
        # Only over HTTPS, because setting it unconditionally would make the
        # cookie unusable on the transport this actually runs over: plain HTTP
        # inside a WireGuard tunnel, where Tailscale is doing the encrypting.
        secure=request.url.scheme == "https",
    )
    log.info(
        "diary sign-in from %s",
        request.client.host if request.client else "unknown",
    )
    return response


@router.post("/logout", summary="Discard the cookie")
def logout() -> Response:
    """Open by design: clearing your own credential needs no credential."""
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(COOKIE_NAME, path="/")
    return response
