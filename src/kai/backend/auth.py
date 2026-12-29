"""Shared-token authentication.

Deliberately the simplest thing that is actually secure for one user with one
machine: a secret in an `Authorization: Bearer` header, compared in constant
time. No users, no expiry - neither of which this deployment has any use for,
and each of which is a thing to get wrong.

What it does provide is the property that matters once tools exist: reaching the
port is no longer the same as being allowed to use it.

`/health` is exempt so a supervisor can poll liveness without holding the
secret. It reveals a version string and nothing else. `/login` and `/logout` are
exempt because they are how a browser obtains and discards a credential.

## Why there is a cookie

A header is unreachable from a phone. Nobody can type `Authorization: Bearer`
into a browser, so the deployment that most wants the diary page - bound to the
tailnet, and therefore required by `load_config` to carry a token - was the one
deployment that could not open it.

The cookie closes that gap under three constraints, each of which is the reason
this is not simply "the token in a cookie":

**It is scoped to the signed-in interface.** `COOKIE_PATHS` and narrow method
allowlists are checked before the value is even looked at. The cookie can load
the UI, restore its current conversation, chat, and use explicitly safe
controls; it cannot approve an action or perform arbitrary memory writes.
Header auth is unchanged and still opens the full API.

**It is not the token.** The cookie holds an HMAC of the token under a fixed
label, so the value in the browser's cookie jar cannot be replayed as a Bearer
header. Derived rather than random so that it needs no server-side session
table and survives a restart - state that a single-user assistant should not
have to keep.

**The token never appears in a URL.** It is posted in a form body. A `?token=`
query string would land in the access log, the browser history and any Referer
the page ever sent, and would be the obvious way to build this wrongly.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware

from kai.config import BackendConfig
from kai.logging import get_logger

log = get_logger(__name__)

OPEN_PATHS = frozenset({"/health", "/login", "/logout"})
SCHEME = "Bearer "

COOKIE_NAME = "kai_diary"

COOKIE_LABEL = b"kai-diary-cookie-v1"
"""Domain separation, and a version. Changing this string invalidates every
cookie ever issued, which is the logout-everywhere switch."""

COOKIE_MAX_AGE = 30 * 24 * 60 * 60
"""Thirty days. A session cookie would expire whenever the phone closed the
browser, which on a phone is constantly - and a login the user has to repeat
daily is a login they will work around."""

COOKIE_PATHS = frozenset(
    {
        "/",
        "/status",
        "/diary",
        "/console",
        "/chat",
        "/companion",
        "/device/view",
        "/device/stream",
        "/device/ws",
        # What Kai said unprompted, for the page that shows it - the same line
        # the page would have heard her say. See `backend/speakup.py`.
        "/device/said",
        # The console's compute strip: which model is loaded where and how
        # full the card is. Status, the same class as the rest of that page.
        "/nodes/compute",
        # The wardrobe's persona cards. Names, descriptions and asset URLs -
        # presentation, the same class of thing as `/avatar/`.
        "/personas",
        # What Kai is showing beside the avatar (Track B). A note Kai put up
        # is on the screen already, and the cookie can already ask Kai anything
        # through `/chat/stream`, so reading the board widens nothing.
        "/canvas",
        "/memory/observed",
        "/memory/candidates",
        "/followups",
        "/followups/current",
        "/vision/camera/live",
        "/vision/workload",
        "/chat/deep-think/status",
        "/memory/conversations/active",
        "/memory/conversations",
    }
)
"""The signed-in pages and the specific read endpoints those pages need.
Mutation and action approval remain token-only.

`/console` was added by Module 32, and it is a real widening stated as one: a
stolen cookie can now *see* what Kai is doing and what it is asking to change.
It still cannot approve any of it, because `SAFE_METHODS` keeps the cookie to
`GET` and `HEAD`, and approving is a `POST` to `/runs/{id}/approve` - a path the
cookie does not cover, under a method it does not allow. The console asks for
the token itself to do that, and keeps it for the browser session only.

The console also displays observed-memory records and generated read-only
advice. Its mutation and action-approval endpoints remain token-only.

`/companion`, `/device/view` and `/device/stream` were added 2026-09-17, and
this is the smallest widening of the three. They expose what the device bus
holds: an activity, an emotion, an expression, a gaze and a revision number.
Not a memory, not a transcript, not a pending write - strictly less than the
console already shows. The stream is included because the face is useless
without it, and a page that authenticates while its data source does not is a
page that renders once and then sits frozen, which is exactly how this was
discovered.

`POST /device` is not opened by any of this. Writing the device state stays a
token-only operation, because `SAFE_METHODS` is `GET` and `HEAD` - so a stolen
cookie can watch Kai's mood and cannot set it.

`/chat/stream` and `/chat/voice` let the signed-in person talk to Kai. The
browser also reads back the active conversation's turns so a refresh preserves
the current day's transcript. Both are explicit UI capabilities; arbitrary
memory writes, forget operations, and approvals remain token-only."""

AVATAR_PREFIX = "/avatar/"
"""The 3D companion's static assets, opened to the cookie 2026-09-25.

A prefix, not an exact path, because a page of geometry is a tree of files - the
module, the wardrobe scripts, and the VRM models - rather than the single URL
every entry in `COOKIE_PATHS` is. It is the smallest widening yet and by the same
test the others passed: what it exposes is presentation. The `.js` is already
public logic and the `.vrm` is a character model - not a memory, a transcript or
a pending write, and strictly less than `/device/stream` already streams. It is
`GET`/`HEAD` only, so the cookie loads the face and, as everywhere else, cannot
act as Kai. The reason it must be here at all is the same one that opened
`/device/stream`: a face served behind auth whose assets are not is a face that
renders once and then 401s every model it reaches for."""

SAFE_METHODS = frozenset({"GET", "HEAD"})

PERSONA_SWITCH = re.compile(r"^/personas/[a-z0-9][a-z0-9-]{0,31}/activate$")

WARDROBE_PRESET = re.compile(r"^/wardrobe/presets(/[A-Za-z0-9_-]{1,64})?$")
"""Saved looks per outfit set: which pieces, hair and accessories she wears. Pure
presentation, the same class of thing as choosing a scene or a persona card, so
the page's cookie may read, save and forget them."""

RELATIONSHIP = re.compile(r"^/personality/relationships(/[a-z]{1,16})?$")
"""The wardrobe's relationship switcher: read the three choices, pick one. The
same class as picking a persona card - a fixed menu, no free text - so the
page's cookie may `GET` it and `PUT` a choice. `PUT /personality`, which takes
any profile at all, stays token-only."""

CANVAS_TIDY = re.compile(r"^/canvas(/items/[a-z]{1,8})?$")
"""The page's own board controls: dismiss a card, clear the board (`DELETE`),
and pick a scene (`PUT /canvas/scene`). Taking a note off a screen or changing
the backdrop is less than the cookie can already ask Kai to do. Putting
something *on* the board (`POST /canvas/items`) stays token-only: a stolen
cookie may tidy the screen, not write on it."""


def _cookie_readable(path: str) -> bool:
    """Paths the read-only cookie may GET: the listed pages, and any avatar asset.

    ``/avatar`` bare is allowed as well as ``/avatar/...`` so the redirect
    StaticFiles issues from the mount root is not blocked before it can happen.
    """
    return (
        path in COOKIE_PATHS
        or bool(re.fullmatch(r"/memory/conversations/\d+/turns", path))
        or bool(re.fullmatch(r"/followups/\d+", path))
        or path == AVATAR_PREFIX.rstrip("/")
        or path.startswith(AVATAR_PREFIX)
    )


COOKIE_POSTS = frozenset(
    {
        "/companion/habits/sync",  # bounded presentation preferences only
        "/vision/camera/direction",
        "/chat/stream",
        "/chat/voice",
        "/chat/deep-think",
        "/memory/conversations",
        "/memory/conversations/active",
        "/speech/say",
        "/speech/cancel",
        # A pat on the head from the page (Phase 6). It makes her happy and
        # nothing else - less than the cookie can do by typing "good girl".
        "/device/touch",
        "/observability/advice",
        "/followups",
        "/followups/claim",
    }
)
"""The POSTs the cookie may make, added 2026-09-17 through 2026-10-09.

`/chat/voice` joined `/chat/stream` for the same reason and on the same
terms: it is talking, not writing. It transcribes and answers but takes
no action a stolen cookie could not already take through `/chat/stream`
- a write still needs a confirmation token the cookie does not carry.
Without it the browser microphone, finally reachable now that the page is
served over HTTPS, would reach a 401 instead of Kai.

`/speech/say` is the narrowest of the four: it turns text into audio and
touches no state at all - not memory, not the model, not a conversation. It
is POST only because a sentence does not belong in a URL. The worst a stolen
cookie does with it is make Venus's CPU read aloud.

The cookie can chat and read its current conversation. It cannot approve a
proposed action or perform arbitrary memory writes. That keeps ordinary
conversation usable while preserving the confirmation boundary for actions.

What the exception does **not** open, and why it stays defensible:

- Every write tool still needs a confirmation token, which is issued per call and
  bound to its arguments (`docs/tools.md`).
- Approving a proposed action is `POST /runs/{id}/approve`, which is not here.
- Arbitrary memory, knowledge, and diary mutations are not here either.

`POST /memory/conversations` is the second entry and creates an empty row and
nothing else. It is here because without it a signed-in page cannot record what
was said - `POST /chat` echoes back the conversation id it was given and does
not create one - and a day of talking to Kai that leaves no turns behind is a
day that teaches it nothing. That is the difference between the growth ladder
having an input and not (`specs/phase-5.md` step 4).

`/` and `/status` joined the read list at the same time: the unified surface is
a page like the others, and it shows the same counts the console does. The
active conversation's turns are readable so a reload can restore today's chat.

So a stolen cookie can now hold a conversation and run the read-only tools the
agent loop runs unattended. That is a real widening, stated as one, and it is
bounded by the same gate that has always stood between talking and doing.
"""


def cookie_value(token: str) -> str:
    """The value a browser holds instead of the token itself."""
    return hmac.new(token.encode("utf-8"), COOKIE_LABEL, hashlib.sha256).hexdigest()


def websocket_authorized(websocket, config: BackendConfig) -> bool:
    """Authenticate a WebSocket handshake (HTTP middleware skips WS scopes)."""
    if not config.requires_auth:
        return True
    token = config.auth_token
    if token is None:
        return False
    header = websocket.headers.get("authorization", "")
    if header.startswith(SCHEME) and secrets.compare_digest(
        header[len(SCHEME) :].strip(), token
    ):
        return True
    jar = websocket.cookies.get(COOKIE_NAME)
    return bool(
        jar
        and _cookie_readable(websocket.url.path)
        and secrets.compare_digest(jar, cookie_value(token))
    )


def _supplied_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.startswith(SCHEME):
        return header[len(SCHEME) :].strip()
    return None


def _wants_html(request: Request) -> bool:
    """Whether this looks like a browser rather than a client of the API."""
    return "text/html" in request.headers.get("accept", "")


class AuthMiddleware(BaseHTTPMiddleware):
    """Rejects unauthenticated requests before a route ever sees them.

    Middleware rather than a per-route dependency on purpose: a dependency has
    to be remembered on every new endpoint, and the one someone forgets is the
    one that matters.
    """

    def __init__(self, app: FastAPI, token: str) -> None:
        super().__init__(app)
        self._token = token
        self._cookie = cookie_value(token)

    def _authorised(self, request: Request) -> bool:
        # compare_digest, not ==, so a wrong credential cannot be narrowed down
        # by timing how long the rejection took.
        supplied = _supplied_token(request)
        if supplied is not None and secrets.compare_digest(supplied, self._token):
            return True

        # The cookie is checked only where it is allowed to work, so that the
        # scope of the weaker credential is decided here rather than by
        # whichever route happens to read it.
        jar = request.cookies.get(COOKIE_NAME)
        if jar is None or not secrets.compare_digest(jar, self._cookie):
            return False
        reading = _cookie_readable(request.url.path) and request.method in SAFE_METHODS
        talking = request.url.path in COOKIE_POSTS and request.method == "POST"
        # Switching persona from the wardrobe. No more than the cookie can
        # already do by saying "switch to Rin" through `/chat/stream`, which
        # it may POST - so refusing the button would protect nothing.
        switching = request.method == "PUT" and bool(
            PERSONA_SWITCH.match(request.url.path)
        )
        tidying = (
            request.method == "DELETE" and bool(CANVAS_TIDY.match(request.url.path))
        ) or (
            request.method == "PUT"
            # The scene behind her and what her body does: both presentation.
            and request.url.path in ("/canvas/scene", "/device/motion")
        )
        dressing = request.method in ("GET", "PUT", "DELETE") and bool(
            WARDROBE_PRESET.match(request.url.path)
        )
        relating = request.method in ("GET", "PUT") and bool(
            RELATIONSHIP.match(request.url.path)
        )
        followup_control = (
            (request.method == "PUT" and request.url.path == "/followups/settings")
            or (
                request.method == "POST"
                and bool(re.fullmatch(r"/followups/\d+/choice", request.url.path))
            )
            or (
                request.method == "DELETE"
                and bool(re.fullmatch(r"/followups/\d+", request.url.path))
            )
        )
        camera_control = (
            request.method == "PUT" and request.url.path == "/vision/camera/live"
        )
        return (
            reading
            or talking
            or switching
            or tidying
            or dressing
            or relating
            or followup_control
            or camera_control
        )

    async def dispatch(self, request: Request, call_next):
        if request.url.path in OPEN_PATHS:
            return await call_next(request)

        if self._authorised(request):
            return await call_next(request)

        log.warning(
            "rejected unauthenticated %s %s from %s",
            request.method,
            request.url.path,
            request.client.host if request.client else "unknown",
        )
        # A browser asking for a page gets the login form, not a JSON error it
        # would render as text. Anything else gets the 401 it can act on.
        if _cookie_readable(request.url.path) and _wants_html(request):
            return RedirectResponse("/login", status_code=303)
        return JSONResponse(
            status_code=401,
            content={
                "error": "AuthenticationError",
                "detail": "missing or invalid credentials",
                "hint": "Send Authorization: Bearer <KAI_AUTH_TOKEN>.",
            },
            headers={"WWW-Authenticate": "Bearer"},
        )


def install_auth(app: FastAPI, config: BackendConfig) -> None:
    """Attach authentication if a token is configured."""
    if not config.requires_auth:
        log.info(
            "no KAI_AUTH_TOKEN set; the API is open to anything that can reach %s",
            config.url,
        )
        return
    assert config.auth_token is not None
    # Starlette types `add_middleware` against a positional-argument
    # factory and cannot express a keyword-only one. The call is correct;
    # the signature it is checked against is not expressive enough.
    app.add_middleware(AuthMiddleware, token=config.auth_token)  # type: ignore[arg-type]
    log.info("authentication enabled")
