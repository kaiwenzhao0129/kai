"""Asking the model how it feels, and taking the answer back out again.

The format here was measured rather than chosen, and the measurement is the
reason these tests exist in this shape. Against qwen3:14b on the runtime host,
asking for `<mood>happy</mood>` scored 2/8 while asking for `<happy>` - the
spelling the model was already producing unprompted - scored 12/12. So the
marker is short and bare, and everything below is about getting it back out
without the answer noticing.
"""

from __future__ import annotations

import dataclasses
import json

import pytest
from fastapi.testclient import TestClient

from kai.backend.app import create_app
from kai.backend.device import EMOTIONS
from kai.backend.mood import MARKERS, PREAMBLE, Stripper, split
from kai.brain import Brain

# -- splitting a whole answer -------------------------------------------------


def test_a_marker_is_taken_off_the_front() -> None:
    assert split("<happy>Good news.") == ("happy", "Good news.")
    assert split("<sad> I am sorry.") == ("sad", "I am sorry.")


def test_no_marker_costs_the_mood_and_never_the_answer() -> None:
    """The direction that matters. A model that ignores the instruction should
    leave Kai expressionless, not speechless."""
    assert split("Just an answer.") == (None, "Just an answer.")
    assert split("") == (None, "")


def test_a_marker_only_counts_at_the_front() -> None:
    """Otherwise a reply *about* moods would be mangled by its own content."""
    mood, text = split("The tag <happy> means pleased.")
    assert mood is None
    assert text == "The tag <happy> means pleased."


def test_the_markers_come_from_the_device_vocabulary() -> None:
    """Restating them here would be a second list to keep in step, and drift
    shows up as a mood the avatar cannot render."""
    assert {m.strip("<>") for m in MARKERS} == EMOTIONS
    assert all(marker in PREAMBLE for marker in MARKERS)


# -- stripping a stream -------------------------------------------------------


def feed_all(fragments: list[str]) -> tuple[str | None, str]:
    stripper = Stripper()
    out = "".join(stripper.feed(f) for f in fragments)
    return stripper.mood, out + stripper.flush()


def test_a_marker_split_across_fragments_is_still_found() -> None:
    """Which is the normal case: a model streams `<`, `hap`, `py>` as it likes."""
    assert feed_all(["<", "hap", "py>", "Good ", "news."]) == ("happy", "Good news.")


def test_a_stream_with_no_marker_is_released_immediately() -> None:
    """The hard case. Waiting for a marker that never comes would stall the
    stream forever, so the buffer goes the moment it cannot become one."""
    stripper = Stripper()
    first = stripper.feed("Sure, ")
    assert first == "Sure, ", "must not be held back"
    assert stripper.mood is None


def test_a_stream_that_is_only_a_partial_marker_is_not_swallowed() -> None:
    """A truncated stream must give back what it was holding."""
    assert feed_all(["<hap"]) == (None, "<hap")


def test_once_decided_nothing_else_is_inspected() -> None:
    """A later `<happy>` in the body is content, not a marker."""
    mood, text = feed_all(["<sad>", "I said ", "<happy>", " once."])
    assert mood == "sad"
    assert text == "I said <happy> once."


@pytest.mark.parametrize("emotion", sorted(EMOTIONS))
def test_every_emotion_survives_the_round_trip(emotion: str) -> None:
    assert feed_all([f"<{emotion}>", "text"]) == (emotion, "text")


# -- through the backend ------------------------------------------------------


def _client(config, adapter, reply, **rest):
    adapter.reply = reply
    app = create_app(
        config=dataclasses.replace(
            config, backend=dataclasses.replace(config.backend, mood=True)
        ),
        brain=Brain(adapter, system_prompt="SYS"),
        **rest,
    )
    return TestClient(app)


def test_off_by_default_the_prompt_is_untouched(client, adapter) -> None:
    """Turning this on rewrites every system prompt. Until something renders an
    expression, that is a cost with no matching benefit."""
    client.post("/chat", json={"prompt": "hi", "system": "be terse"})
    system = adapter.seen[-1][0].content
    assert system.startswith("be terse")
    # The claim is about the *mood* preamble, not about the prompt being one
    # line: today's date rides here too, unconditionally.
    assert PREAMBLE not in system


def test_on_the_marker_reaches_the_device_and_not_the_client(
    config, adapter, memory, tools, personality, planner, speech, diary
) -> None:
    """The marker never leaves the server.

    Clients predate it - the desktop UI, the phone, anything reading /chat -
    and cannot be expected to strip something they were not written to expect.
    A user who sees `<happy>` in a reply is looking at a bug.
    """
    with _client(
        config,
        adapter,
        "<happy>Good news.",
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
    ) as client:
        body = client.post("/chat", json={"prompt": "hi", "system": "be terse"}).json()
        assert body["text"] == "Good news."
        assert "<happy>" not in body["text"]
        assert client.get("/device").json()["emotion"] == "happy"
        assert adapter.seen[-1][0].content.startswith("be terse")
        assert PREAMBLE in adapter.seen[-1][0].content


def test_the_stream_strips_the_marker_and_sets_the_mood_early(
    config, adapter, memory, tools, personality, planner, speech, diary
) -> None:
    """Early is the whole point.

    The face should change as Kai starts speaking, not once the answer is
    finished - an expression that arrives a beat late reads as a delayed
    reaction rather than a feeling. So the mood is set from the first fragments,
    not from the completed text.
    """
    with _client(
        config,
        adapter,
        "<surprised>A raccoon!",
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
    ) as client:
        with client.stream("POST", "/chat/stream", json={"prompt": "hi"}) as response:
            tokens = [
                line for line in response.iter_lines() if line.startswith("data:")
            ]

        streamed = "".join(
            json.loads(line.removeprefix("data:"))["text"]
            for line in tokens
            if '"text"' in line
        )
        assert streamed == "A raccoon!"
        assert "<surprised>" not in streamed
        assert client.get("/device").json()["emotion"] == "surprised"


# -- the model's own spellings (2026-09-29) --------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        "Relaxed  Just chatting then.",
        "Relaxed\nJust chatting then.",
        "Relaxed: Just chatting then.",
        "[relaxed] Just chatting then.",
        "(Relaxed) Just chatting then.",
        "**Relaxed** Just chatting then.",
        "<Relaxed>  \nJust chatting then.",
    ],
)
def test_a_marker_spelled_the_models_way_is_still_a_marker(raw: str) -> None:
    assert split(raw) == ("relaxed", "Just chatting then.")


@pytest.mark.parametrize(
    "answer",
    [
        "Happy to help with that.",
        "Excited about it?",
        "Relaxed, mostly.",
        "Surprised me too.",
    ],
)
def test_an_answer_that_starts_with_a_mood_word_is_left_alone(answer: str) -> None:
    assert split(answer) == (None, answer)


@pytest.mark.parametrize(
    "fragments",
    [
        ["Rel", "axed ", " Just", " chatting."],
        ["Neutral", " ", " ", "Just chatting."],
        ["[conc", "erned]", ": Just chatting."],
    ],
)
def test_the_stream_strips_the_models_spellings_too(fragments: list[str]) -> None:
    stripper = Stripper()
    out = "".join(stripper.feed(f) for f in fragments) + stripper.flush()
    assert stripper.mood in ("relaxed", "neutral", "concerned")
    assert out.lstrip() == "Just chatting."


def test_the_stream_lets_a_mood_word_answer_through() -> None:
    stripper = Stripper()
    out = (
        "".join(stripper.feed(f) for f in ["Happy", " to", " help."]) + stripper.flush()
    )
    assert (stripper.mood, out) == (None, "Happy to help.")


def test_a_marker_behind_an_opening_quote_is_still_stripped() -> None:
    """The uncensored model opened a reply with a quotation mark (2026-09-30)."""
    q = chr(34)
    assert split(q + "<surprised> A fight at night.") == (
        "surprised",
        "A fight at night.",
    )
    stripper = Stripper()
    out = "".join(stripper.feed(f) for f in [q, "<sur", "prised>", " A fight."])
    assert (stripper.mood, (out + stripper.flush()).strip()) == (
        "surprised",
        "A fight.",
    )
    quoted = q + "Quoted" + q + " words first."
    assert split(quoted) == (None, quoted)


def test_a_bare_mood_word_before_a_capital_is_a_marker() -> None:
    """ "Relaxed You know what's wild?" (2026-09-30). Happy is left out of this
    one, because "Happy Birthday" is an answer."""
    assert split("Relaxed You know what is wild?") == (
        "relaxed",
        "You know what is wild?",
    )
    assert split("Happy Birthday to you.") == (None, "Happy Birthday to you.")
    assert split("Relaxed evening, mostly.") == (None, "Relaxed evening, mostly.")
    stripper = Stripper()
    out = (
        "".join(stripper.feed(f) for f in ["Relaxed", " ", "You know."])
        + stripper.flush()
    )
    assert (stripper.mood, out.strip()) == ("relaxed", "You know.")
