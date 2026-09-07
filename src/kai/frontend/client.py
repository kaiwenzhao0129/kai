"""The only place the frontend talks to the backend.

Every network call lives here. Widgets receive plain Python objects and never
see HTTP, which is what keeps the "frontend contains no AI logic" boundary real
rather than aspirational.

Uses `urllib` rather than an HTTP library, matching the brain's reasoning: the
surface is a couple of JSON calls plus an event stream, which does not justify
another dependency.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

DEFAULT_TIMEOUT = 180.0


class BackendError(Exception):
    """The backend could not be reached, or refused the request.

    Deliberately not a `KaiError`: the frontend is a separate process that may
    be talking to a backend on another machine. It should not pretend to share
    the server's exception hierarchy.
    """

    def __init__(
        self, message: str, *, status: int | None = None, hint: str | None = None
    ):
        super().__init__(message)
        self.status = status
        self.hint = hint


@dataclass(frozen=True, slots=True)
class Turn:
    role: str
    content: str


@dataclass(frozen=True, slots=True)
class Conversation:
    """One past conversation, enough to choose it from a list."""

    id: int
    title: str | None
    started_at: str
    turn_count: int

    def label(self) -> str:
        """What a person picks from a menu.

        The title when there is one, otherwise the day and the size - because
        "12 turns on 05 Sep" is a better handle than "conversation 7", and the
        server does not invent titles.
        """
        if self.title:
            return self.title
        day = self.started_at[:10]
        return f"{self.turn_count} turn{'' if self.turn_count == 1 else 's'} - {day}"


@dataclass(frozen=True, slots=True)
class Answer:
    """A complete reply, with what it took to produce it.

    `route` and `degraded` are why this exists alongside `stream_chat`. Modules
    22 and 30 made the backend say which model answered and what it could not
    reach, and until now the only client a person used threw both away.
    """

    text: str
    model: str
    route_reason: str = ""
    degraded: tuple[str, ...] = ()
    pending_tool: dict[str, Any] | None = None
    recalled: int = 0


@dataclass(frozen=True, slots=True)
class Status:
    version: str
    environment: str
    provider: str
    model: str
    available: bool
    streaming: bool
    modules: list[dict[str, Any]] = field(default_factory=list)


class BackendClient:
    """Synchronous client. Callers run it off the UI thread."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8765",
        timeout: float = DEFAULT_TIMEOUT,
        opener: Callable[..., Any] = urllib.request.urlopen,
        auth_token: str | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._opener = opener
        self._auth_token = auth_token

    # -- plumbing ---------------------------------------------------------

    def _request(
        self, path: str, payload: dict | None = None, timeout: float | None = None
    ):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self._auth_token:
            headers["Authorization"] = f"Bearer {self._auth_token}"
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers=headers,
            method="POST" if data else "GET",
        )
        return self._opener(request, timeout=timeout or self.timeout)

    @staticmethod
    def _fail(exc: Exception) -> BackendError:
        if isinstance(exc, urllib.error.HTTPError):
            try:
                body = json.loads(exc.read().decode("utf-8"))
            except Exception:
                body = {}
            if exc.code == 401:
                return BackendError(
                    "the backend rejected these credentials",
                    status=401,
                    hint="Set KAI_AUTH_TOKEN to the same value the backend uses.",
                )
            return BackendError(
                body.get("detail") or f"backend returned HTTP {exc.code}",
                status=exc.code,
                hint=body.get("hint"),
            )
        if isinstance(exc, urllib.error.URLError):
            return BackendError(
                f"cannot reach the backend: {exc.reason}. Is `kai-backend` running?"
            )
        return BackendError(str(exc))

    # -- api --------------------------------------------------------------

    def health(self) -> bool:
        """Cheap liveness check. Never raises."""
        try:
            with self._request("/health", timeout=5.0) as response:
                return json.loads(response.read())["status"] == "ok"
        except Exception:
            return False

    def status(self) -> Status:
        try:
            with self._request("/status", timeout=30.0) as response:
                body = json.loads(response.read())
        except Exception as exc:
            raise self._fail(exc) from exc
        return Status(
            version=body["version"],
            environment=body["environment"],
            provider=body["brain_provider"],
            model=body["brain_model"],
            available=body["brain_available"],
            streaming=body.get("brain_streaming", False),
            modules=body.get("modules", []),
        )

    def start_conversation(self, title: str | None = None) -> int:
        """Create a server-side conversation and return its id."""
        path = "/memory/conversations"
        if title:
            path += f"?title={urllib.parse.quote(title)}"
        try:
            with self._request(path, payload={}, timeout=30.0) as response:
                return int(json.loads(response.read())["id"])
        except Exception as exc:
            raise self._fail(exc) from exc

    def conversations(self, limit: int = 20) -> list[Conversation]:
        """Recent conversations, most recently active first."""
        try:
            with self._request(
                f"/memory/conversations?limit={int(limit)}", timeout=30.0
            ) as response:
                body = json.loads(response.read())
        except Exception as exc:
            raise self._fail(exc) from exc
        return [
            Conversation(
                id=row["id"],
                title=row.get("title"),
                started_at=row.get("started_at", ""),
                turn_count=row.get("turn_count", 0),
            )
            for row in body
        ]

    def history(self, conversation_id: int, limit: int | None = None) -> list[Turn]:
        """The turns of one conversation, oldest first."""
        path = f"/memory/conversations/{int(conversation_id)}/turns"
        if limit is not None:
            path += f"?limit={int(limit)}"
        try:
            with self._request(path, timeout=30.0) as response:
                body = json.loads(response.read())
        except Exception as exc:
            raise self._fail(exc) from exc
        return [Turn(role=row["role"], content=row["content"]) for row in body]

    def chat(
        self,
        prompt: str,
        conversation_id: int | None = None,
        history: Sequence[Turn] = (),
        use_tools: bool = False,
    ) -> Answer:
        """One complete reply, rather than a stream.

        The path that supports tools: `/chat/stream` deliberately does not run
        the agent loop, because a tool call is a decision that has to finish
        before anything can be said about it. A client offering tools has to
        wait for the whole answer, and this is that wait made explicit.
        """
        payload: dict = {"prompt": prompt, "use_tools": use_tools}
        if conversation_id is not None:
            payload["conversation_id"] = conversation_id
        else:
            payload["history"] = [
                {"role": t.role, "content": t.content} for t in history
            ]
        try:
            with self._request("/chat", payload) as response:
                body = json.loads(response.read())
        except Exception as exc:
            raise self._fail(exc) from exc
        route = body.get("route") or {}
        return Answer(
            text=body.get("text", ""),
            model=body.get("model", ""),
            route_reason=route.get("reason", ""),
            degraded=tuple(body.get("degraded", ())),
            pending_tool=body.get("pending_tool"),
            recalled=body.get("recalled", 0),
        )

    def run_confirmed(self, tool: str, arguments: dict[str, Any]) -> str:
        """Run a tool a person has just approved, and return its output.

        Two requests, because that is the design rather than an inconvenience.
        `POST /tools/execute` without a confirmation *mints* a token and refuses
        with 409; the same call carrying the token runs. A model can name a
        tool, and only the second request runs it.

        **Call this only from a person's decision.** The summary they approved
        came from `tools.summarise`, written from the real arguments, and the
        same arguments are sent here - so what runs is what they read. A caller
        that invoked this on a model's say-so would be the hole the whole
        confirmation model exists to prevent.
        """
        payload = {"tool": tool, "arguments": arguments}
        try:
            with self._request("/tools/execute", payload) as response:
                # Ran without needing a token, so it was read-only after all.
                return str(json.loads(response.read()).get("output", ""))
        except urllib.error.HTTPError as exc:
            if exc.code != 409:
                raise self._fail(exc) from exc
            body = json.loads(exc.read())
            token = body.get("confirmation_token")
            if not token:
                raise BackendError("no confirmation token was offered") from exc
        except Exception as exc:
            raise self._fail(exc) from exc

        payload["confirmation"] = token
        try:
            with self._request("/tools/execute", payload) as response:
                return str(json.loads(response.read()).get("output", ""))
        except Exception as exc:
            raise self._fail(exc) from exc

    def stream_chat(
        self,
        prompt: str,
        history: Sequence[Turn] = (),
        system: str | None = None,
        conversation_id: int | None = None,
    ) -> Iterator[str]:
        """Yield answer fragments.

        An `error` event is raised as `BackendError` rather than yielded, so a
        failed generation cannot be mistaken for content by the caller.
        """
        payload: dict = {"prompt": prompt}
        if conversation_id is not None:
            # The server owns the history; sending both is rejected.
            payload["conversation_id"] = conversation_id
        else:
            payload["history"] = [
                {"role": t.role, "content": t.content} for t in history
            ]
        if system:
            payload["system"] = system

        try:
            response = self._request("/chat/stream", payload)
        except Exception as exc:
            raise self._fail(exc) from exc

        with response:
            event = None
            for raw_line in response:
                line = raw_line.decode("utf-8").rstrip("\n")
                if line.startswith("event: "):
                    event = line[7:]
                elif line.startswith("data: "):
                    data = json.loads(line[6:])
                    if event == "token":
                        yield data.get("text", "")
                    elif event == "error":
                        raise BackendError(
                            data.get("detail", "generation failed"),
                            status=data.get("status"),
                            hint=data.get("hint"),
                        )
