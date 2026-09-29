"""Kai speaking first - on her own page, when a task a person wrote says so.

Item 12 of the owner's v1.1 brief (2026-09-29). Everything else Kai says is an
answer; this is the one place she starts. It is built so that it cannot become
the thing `docs/outbound.md` forbids - a model composing words that arrive
under Kai's name with outside text in its context:

- **Only a task starts it.** `speak_up` is an action (`backend/actions.py`),
  never a tool: a person writes the task and chooses when -
  `POST /tasks {"name": "check-in", "action": "speak_up", "trigger": "daily",
  "daily_at": "19:30"}`.
  No task, no unprompted speech. The stop switch stops it like any task.
- **Only her own state reaches the model**: the clock and place, her mood, her
  own recent diary, and the owner's pinned profile (`Grounding`). No memory
  recall, no inbound events, no tools - nothing a stranger could have written.
- **Only her page hears it.** The line goes to `GET /device/said`, and its id
  rides the device stream (`said`); the home page shows it and says it. It is
  never sent to a phone - that stays `notify`, whose words a person wrote.
- **She does not interrupt, talk to an empty room, or fill silence for its
  own sake**: nobody watching, or a conversation within `quiet_minutes`, and
  nothing is generated; and the model may answer SKIP.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

PROMPT = (
    "Nobody has said anything to you. You are choosing to speak first, on your "
    "own screen, to Kaiwen, who has it open. {hint}"
    "Say one or two short, natural sentences, the way you would in the same room: "
    "a real thought, something from your diary, a question about Kaiwen's day, or "
    "the time of day. Not a greeting card, not an offer of help, no list. If "
    "nothing is worth saying right now, reply with exactly SKIP."
)

SKIP = "SKIP"
QUIET_MINUTES = 20.0
"""A conversation this recent is still going on; speaking into it would be
interrupting, not starting."""

MAX_CHARS = 400


@dataclass(frozen=True, slots=True)
class Line:
    id: int
    text: str
    at: str
    conversation_id: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "text": self.text,
            "at": self.at,
            "conversation_id": self.conversation_id,
        }


class Said:
    """The lines Kai started, newest last. Only the newest is served."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._latest: Line | None = None
        self._next = 1

    def add(self, text: str, conversation_id: int | None = None) -> Line:
        with self._lock:
            line = Line(
                id=self._next,
                text=text,
                at=datetime.now(UTC).isoformat(),
                conversation_id=conversation_id,
            )
            self._next += 1
            self._latest = line
            return line

    def latest(self) -> Line | None:
        with self._lock:
            return self._latest


def clean(reply: str) -> str | None:
    """The model's line, or None when it chose to say nothing."""
    text = " ".join(reply.split()).strip().strip('"').strip()
    if not text or text.upper().rstrip(".!") == SKIP:
        return None
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS].rsplit(" ", 1)[0] + " ..."
    return text
