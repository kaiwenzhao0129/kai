"""Past conversations, as an index and a bounded read.

Found by asking, on the live deployment: "what did we talk about before?"

    I don't have access to our previous conversation.

Which was true. Kai holds three different things about the past and could
reach two of them: **memories** are distilled facts and are recalled
automatically, **the diary** is one entry per finished day and became reachable
in the previous change. The third - what was actually said - was stored, listed
at `/memory/conversations`, rendered by the desktop client, and reachable by
nothing the model could call.

## Three ways in, in order of restraint

`query` searches what was actually said and returns the matching lines with
the conversation they came from. No argument returns an **index**. An `id`
returns one conversation's messages.

## An index first, and a read only if asked

The obvious shape is "give the model the transcript", and it is wrong. A
transcript is the least distilled thing here: it is long, it is mostly
pleasantries, and dropping it into a prompt is how a context window is spent
badly and how a passing remark from three weeks ago becomes load-bearing.
`read_diary` refused to do this and pointed here; this is the answer it was
pointing at.

So: no argument returns an **index** - when, how long, and the opening line as a
handle. That is usually the whole answer, because "what did we talk about
before" is asking for a subject, not a recording. Only a specific `id` returns
turns, and even then a bounded number of them.

## The current conversation is excluded

Its turns are already in the prompt as history. Offering them back would spend
the window twice on the same text, and would let "before" quietly mean "now".
Read from the ambient turn rather than taken as an argument, exactly as
`propose_plan` reads it: which conversation is asking is a fact about the
request, not something a model should be able to name.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kai.errors import MemoryNotFoundError, ToolInputError
from kai.logging import get_logger
from kai.tools.base import Parameter, Permission, Result

log = get_logger(__name__)

DEFAULT_LIMIT = 8
MAX_LIMIT = 30
MAX_TURNS = 40
TURN_CHARS = 400
"""Per turn, when reading one conversation. A long exchange is the case this
exists for and also the case that could fill the window, so it is trimmed rather
than trusted."""


def _preview(turns: list[Any]) -> str:
    """The opening user line, as a handle on what a conversation was about.

    `client.py` reached the same conclusion for the desktop list: *"12 turns on
    05 Sep" is a better handle than "conversation 7"*. The first thing the
    person said is better than either.
    """
    for turn in turns:
        if turn.role == "user" and turn.content.strip():
            text = " ".join(turn.content.split())
            return text[:120] + ("..." if len(text) > 120 else "")
    return "(nothing was said)"


class RecallConversations:
    """Look back at what was actually said, without dragging it all in."""

    name = "recall_conversations"
    description = (
        "Look back at earlier conversations with this user. Pass 'query' to "
        "search what was actually said - use this for 'what did I say about "
        "X'. With no arguments it lists recent conversations: when, how long, "
        "and how each opened, which is usually enough for 'what did we talk "
        "about before'. Pass 'id' from that list to read one. The current "
        "conversation is never included; you already have it."
    )
    permission = Permission.READ
    parameters = (
        Parameter(
            name="query",
            description=(
                "Words to search for in what was said. Omit to list recent "
                "conversations instead."
            ),
            required=False,
        ),
        Parameter(
            name="id",
            description=(
                "A conversation id from the list, to read its messages. "
                "Omit to list recent conversations instead."
            ),
            required=False,
            type="integer",
        ),
        Parameter(
            name="limit",
            description=(
                f"How many conversations to list. Default {DEFAULT_LIMIT}, "
                f"maximum {MAX_LIMIT}."
            ),
            required=False,
            type="integer",
        ),
    )

    def __init__(self, memory: Any) -> None:
        self._memory = memory

    def run(self, arguments: Mapping[str, Any]) -> Result:
        raw_id = arguments.get("id")
        if raw_id not in (None, ""):
            return self._one(_as_int(raw_id, "id"))
        query = str(arguments.get("query") or "").strip()
        if query:
            return self._search(query, arguments.get("limit"))
        return self._index(arguments.get("limit"))

    # -- searching ---------------------------------------------------------

    def _search(self, query: str, raw_limit: Any) -> Result:
        """Matching lines, with the conversation each came from.

        Lines rather than whole conversations, and that is the restraint that
        makes this safe to offer: the answer to "what did I say about the eGPU"
        is a sentence, not a transcript. The conversation id comes back beside
        each one so the model can ask for the rest if the sentence is not
        enough.
        """
        from kai.backend.interface import current_conversation

        limit = (
            DEFAULT_LIMIT if raw_limit in (None, "") else _as_int(raw_limit, "limit")
        )
        limit = max(1, min(limit, MAX_LIMIT))
        here = current_conversation.get()

        found = [
            turn
            for turn in self._memory.search_turns(query, limit=limit + MAX_TURNS)
            if turn.conversation_id != here
        ][:limit]
        if not found:
            # Said plainly, because a model told only "no results" reports that
            # it has no access to past conversations at all - which is the
            # sentence this whole module exists to stop it saying.
            return Result(
                tool=self.name,
                ok=True,
                output=(
                    f"Nothing in any earlier conversation matches {query!r}. "
                    f"Earlier conversations exist and were searched."
                ),
                data={"query": query, "count": 0},
            )

        lines = []
        for turn in found:
            when = turn.created_at.astimezone()
            text = " ".join(turn.content.split())
            if len(text) > TURN_CHARS:
                text = text[:TURN_CHARS] + "..."
            lines.append(
                f"#{turn.conversation_id} - {when.day} {when:%B} - {turn.role}: {text}"
            )
        log.info("found %d matching conversation turns", len(found))
        return Result(
            tool=self.name,
            ok=True,
            output=(
                f"Lines matching {query!r}, best match first. Pass the id to "
                f"read the whole conversation:\n" + "\n".join(lines)
            ),
            data={
                "query": query,
                "count": len(found),
                "ids": sorted({turn.conversation_id for turn in found}),
            },
        )

    # -- the index ---------------------------------------------------------

    def _index(self, raw_limit: Any) -> Result:
        from kai.backend.interface import current_conversation

        limit = (
            DEFAULT_LIMIT if raw_limit in (None, "") else _as_int(raw_limit, "limit")
        )
        limit = max(1, min(limit, MAX_LIMIT))
        here = current_conversation.get()

        # One extra, so excluding the current conversation cannot silently
        # shorten the answer by one.
        found = self._memory.conversations(limit=limit + 1)
        past = [c for c in found if c.id != here][:limit]
        if not past:
            return Result(
                tool=self.name,
                ok=True,
                output=(
                    "There are no earlier conversations. This is the first one, "
                    "or the others have been deleted."
                ),
                data={"count": 0},
            )

        lines = []
        for conversation in past:
            turns = self._memory.history(conversation.id, limit=MAX_TURNS)
            when = conversation.started_at.astimezone()
            lines.append(
                f"#{conversation.id} - {when:%A} {when.day} {when:%B}, "
                f"{conversation.turn_count} turns - opened: "
                f"{_preview(turns)}"
            )
        log.info("listed %d past conversations", len(past))
        return Result(
            tool=self.name,
            ok=True,
            output=(
                "Earlier conversations, newest first. Pass an id to read one:\n"
                + "\n".join(lines)
            ),
            data={"count": len(past), "ids": [c.id for c in past]},
        )

    # -- one of them -------------------------------------------------------

    def _one(self, conversation_id: int) -> Result:
        from kai.backend.interface import current_conversation

        if conversation_id == current_conversation.get():
            # Not an error. The model asked for something it already has, and
            # saying so is more use than a transcript of the present.
            return Result(
                tool=self.name,
                ok=True,
                output=(
                    "That is the conversation you are in. Its messages are "
                    "already in front of you."
                ),
                data={"id": conversation_id, "current": True},
            )

        try:
            turns = self._memory.history(conversation_id, limit=MAX_TURNS)
        except MemoryNotFoundError:
            # Absence is an answer, and not the same answer as a fault. Let
            # this propagate and the model apologises for a broken system
            # instead of saying there is nothing there - which is the habit
            # `read_diary` had to be written carefully to avoid too.
            turns = []
        if not turns:
            return Result(
                tool=self.name,
                ok=True,
                output=(
                    f"There is no conversation #{conversation_id}, or it has no "
                    f"messages."
                ),
                data={"id": conversation_id, "found": False},
            )

        body = []
        for turn in turns:
            text = " ".join(turn.content.split())
            if len(text) > TURN_CHARS:
                text = text[:TURN_CHARS] + "..."
            body.append(f"{turn.role}: {text}")
        log.info("read conversation #%s (%d turns)", conversation_id, len(turns))
        return Result(
            tool=self.name,
            ok=True,
            output=f"Conversation #{conversation_id}:\n" + "\n".join(body),
            data={"id": conversation_id, "found": True, "turns": len(turns)},
        )


def _as_int(value: Any, field: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ToolInputError(f"{field} must be a number, not {value!r}") from exc


def conversation_tools(memory: Any) -> tuple:
    """The recall tool, when there is a memory to recall from."""
    if memory is None:
        return ()
    return (RecallConversations(memory),)
