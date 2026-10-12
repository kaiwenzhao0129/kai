"""What the device is doing, and who is allowed to say so.

A companion device with no visible state is unusable: you cannot tell whether
it is listening, thinking, or broken (`docs/companion-device.md`). Every design
for the physical device answers that the same way — an LED that changes, a head
that turns, an avatar whose gaze follows you — and those are three renderings of
one fact rather than three features.

This module is that one fact. It holds what the device is currently doing and
lets anything subscribe to changes.

## Why it lives in the backend rather than in a module

Modules own domain logic and the backend composes them (`docs/architecture.md`).
Device state is not domain logic - it is ephemeral, in-memory, and exists only
to be fanned out. It also has to be *one* object shared by every connection,
which is what `app.state` is for.

## Why it is not persisted

Device state describes the present tense. After a restart the honest answer is
`idle`, because nothing is listening and nothing is being said, and a value
recovered from disk would be a claim about a world that no longer exists. This
is the opposite of memory, which exists precisely to survive restarts.

## One writer per field, no transactions

There is exactly one device, so contention is not a real problem: the face
tracker owns `gaze`, the voice loop owns `state`, the brain owns `emotion`.
Updates are partial for that reason - a face tracker should not have to know
what an emotion is in order to report where you are looking.

## The consumers must not diverge

The avatar renderer and the ESP32 driving servos and LEDs both read from here,
and the whole point is that they agree: if the head turns right, the gaze goes
right and the light shifts with it. Three components rendering the same state
reads as one creature; three components each deciding for themselves reads as a
box of parts. That is why this is a bus and not a set of endpoints.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, replace
from typing import Any, Final, Literal

from kai.companion import Attention, Controller, Intent
from kai.logging import get_logger

log = get_logger(__name__)

Activity = Literal["idle", "listening", "thinking", "speaking"]
Emotion = Literal[
    "neutral",
    "happy",
    "sad",
    "angry",
    "relaxed",
    "surprised",
    "confused",
    "excited",
    "annoyed",
    "concerned",
]

CONTROLLER: Final[Controller] = Controller()
"""The one thing that knows both vocabularies.

Stateless, so a module-level instance is a convenience rather than shared
state. It is here because this is where intent becomes something a renderer
can draw, and `kai/companion/` is forbidden to know that a renderer exists."""

ACTIVITIES: Final[frozenset[str]] = frozenset(
    {"idle", "listening", "thinking", "speaking"}
)

MOVES: Final[tuple[str, ...]] = ("stand", "walk", "sit", "closer", "back")
"""Where her body goes (Phase 6). `walk` is a stroll to another spot; `closer`
and `back` move toward and away from the person; `sit` and `stand` are what
they say."""

GESTURES: Final[tuple[str, ...]] = (
    "wave",
    "point",
    "clap",
    "heart",
    "shrug",
    "stretch",
    "pickup",
    "putdown",
    "drink",
    "feed",
    "hug",
)
"""What her hands do (2026-10-01). `heart` is a heart made with both hands;
`pickup` brings a small table and something on it, which she then holds until
`putdown`; `drink` sips from a cup; `feed` brings an apple to her mouth; and
`hug` is a short two-arm embrace."""

MOTIONS: Final[tuple[str, ...]] = MOVES + GESTURES
"""Everything her body can be asked to do. The page animates them
(`avatar/body.js`, `avatar/gestures.js`) - this is only the word."""

EMOTIONS: Final[frozenset[str]] = frozenset(
    {
        # The VRM standard expression presets, which is not a coincidence.
        "neutral",
        "happy",
        "sad",
        "angry",
        "relaxed",
        "surprised",
        # Two that VRM does not have, added 2026-09-17 because the model kept
        # reaching for them. See below.
        "confused",
        "excited",
        # Two more on 2026-09-29, from the owner's v1.1 brief: the feelings
        # short of `angry` and `sad` that a companion needs most - irritation
        # at a thing, and worry for someone. Blended from presets like the two
        # above (`companion/models.py`, `avatar/kai-avatar.js`).
        "annoyed",
        "concerned",
    }
)
"""What Kai can feel. Six are VRM presets; two are not.

Taking the format's vocabulary meant an avatar could map an emotion to a
blendshape without a translation table, and a model downloaded from anywhere
already speaks it. That is still why the first six are these six.

**`confused` and `excited` were added on evidence, not taste.** `specs/phase-5.md`
asked for them, and the question was whether the model would use them correctly
or whether they would be two more words nobody says. Measured against
`qwen3:14b` on this host, with `mood.py`'s own method:

| | matched the expected mood |
|---|---|
| the six presets alone | **8 / 12** |
| the same cases with both added | **7 / 7** |

The failures were the useful part, exactly as they were when the marker format
was chosen. Given only six, the model answered three "why does this contradict
itself" cases with `<surprised>` - the nearest available word and the wrong one -
and it emitted `<excited>` for a case where that marker *was not on the list at
all*. It wanted the vocabulary before it was given it.

The cost is that `emotion` and VRM preset are no longer the same set, so
`companion.Controller` now translates rather than passing the word through. That
is what the controller is for, and the line between the two vocabularies was
drawn in `companion/models.py` precisely so this could happen without the brain
learning about blendshapes.
"""

ATTENTIONS: Final[frozenset[str]] = frozenset(a.value for a in Attention)
"""Taken from `kai/companion/`, not restated. A second list here would be a
second thing to keep in step, which is how a renderer ends up with an attention
it cannot place."""

HEARTBEAT_SECONDS: Final[float] = 15.0
"""How long a subscriber waits before being sent a comment frame.

Not a poll. A subscriber is woken the instant anything changes; this only fires
when nothing has, and exists so that a dead connection is discovered by the
write failing rather than by a stream that is silent forever and
indistinguishable from a device that is simply calm.
"""

QUEUE_DEPTH: Final[int] = 32
"""How far behind a subscriber may fall before it starts losing frames.

Deep enough that no realistic burst reaches it, and bounded because an
unbounded queue behind a stalled reader is a memory leak with a slow fuse. On
overflow the *oldest* frame is dropped rather than the newest: this is state,
not events, so the freshest value is the one that matters and a subscriber that
missed an intermediate pose has lost nothing it needed. `revision` tells it a
gap happened if it cares.
"""


@dataclass(frozen=True, slots=True)
class DeviceState:
    """What the device is doing right now."""

    activity: Activity = "idle"
    emotion: Emotion = "neutral"
    audio_output_enabled: bool = True
    """Whether clients should play Kai's generated voice."""

    audio_input_enabled: bool = True
    """Whether browser clients may capture microphone input."""

    display_dimming_percent: int = 100
    """The requested Venus display brightness, when controlled by hardware."""

    audio_output_volume_percent: int = 100
    """Requested system output volume, mirrored from the Venus host."""

    display_power_on: bool = True
    """Whether the physical companion display is on."""

    expression: str = "neutral"
    """What the face is doing this instant, as a VRM expression preset.

    Derived from the emotion and the activity by `kai/companion/`, never posted
    directly. An emotion changes slowly and an expression changes with what Kai
    is busy with, and a renderer given only the first cannot tell the
    difference between neutral-while-idle and neutral-while-thinking."""

    attention: str = Attention.AHEAD.value
    """Where Kai is looking, named rather than measured.

    The gaze below is this, in radians. Both are carried because they are for
    different readers: a renderer needs the angles, and anything reasoning about
    what Kai is doing needs the word. `specs/phase-4.md` §10's "Kai's house",
    at the smallest scale that has something to produce it."""

    yaw: float = 0.0
    """Where the device is looking, left-negative, in radians."""

    pitch: float = 0.0
    """Where the device is looking, down-negative, in radians."""

    persona: str = "kai"
    """Which persona is speaking. The page loads that package's body when this
    changes; its one writer is `backend/personas.py`."""

    said: int = 0
    """The id of the newest line Kai said unprompted (`backend/speakup.py`).
    Only the number rides the bus; a page that sees it move fetches
    `GET /device/said`. Its one writer is the `speak_up` action."""

    motion: str = "stand"
    """The last thing her body was asked to do, one of `MOTIONS`."""

    moved: int = 0
    """Bumped each time a motion is asked for, so the same one twice - `walk`,
    then `walk` - is two strolls and not one."""

    canvas: int = 0
    """The board's revision (`kai/canvas/`). Only the number rides the bus:
    face tracking pushes frames at 30 fps, and carrying three notes on every one
    of them would be the canvas taxing the face. A page that sees this change
    fetches `GET /canvas`. Its one writer is the canvas itself."""

    revision: int = 0
    """Bumped on every accepted change.

    A client that reconnects can tell whether it missed anything, and a test can
    assert that a no-op update did not wake every subscriber.
    """

    def as_dict(self) -> dict[str, Any]:
        return {
            "activity": self.activity,
            "emotion": self.emotion,
            "audio_output_enabled": self.audio_output_enabled,
            "audio_input_enabled": self.audio_input_enabled,
            "display_dimming_percent": self.display_dimming_percent,
            "audio_output_volume_percent": self.audio_output_volume_percent,
            "display_power_on": self.display_power_on,
            "expression": self.expression,
            "attention": self.attention,
            "gaze": {"yaw": self.yaw, "pitch": self.pitch},
            "persona": self.persona,
            "canvas": self.canvas,
            "said": self.said,
            "motion": self.motion,
            "moved": self.moved,
            "revision": self.revision,
        }


class Device:
    """The current device state, and a way to watch it change.

    State is guarded by a plain lock because writers are sync route handlers on
    a threadpool. Subscribers are asynchronous and each hold a queue, which is
    the part that matters: an earlier version blocked a worker thread for the
    life of every connection, and enough subscribers would have exhausted the
    pool and stopped the backend answering anything at all. A bus whose failure
    mode is "the whole service hangs" is the wrong bus.
    """

    def __init__(self, state: DeviceState | None = None) -> None:
        self._state = state if state is not None else DeviceState()
        self._lock = threading.Lock()
        # What her body is doing, from the motions it has been given: the last
        # motion alone forgets a cup the moment she waves.
        self._seated = False
        self._holding = False
        self._subscribers: set[
            tuple[asyncio.AbstractEventLoop, asyncio.Queue[DeviceState]]
        ] = set()

    @property
    def state(self) -> DeviceState:
        """The current state. Cheap, and safe to call from anywhere."""
        with self._lock:
            return self._state

    def body_context(self) -> str:
        """Her body, for her context block - or nothing while she is just
        standing there. Without it, "put it down" after she had picked up a
        cup got "Put what down?" (2026-10-01)."""
        doing = []
        if self._seated:
            doing.append("sitting on a stool")
        if self._holding:
            doing.append("holding something you picked up, in your right hand")
        if not doing:
            return ""
        return "On Kaiwen's screen right now you are " + " and ".join(doing) + "."

    @property
    def subscriber_count(self) -> int:
        """How many streams are open. For tests and `/system`."""
        with self._lock:
            return len(self._subscribers)

    def update(
        self,
        *,
        activity: str | None = None,
        emotion: str | None = None,
        audio_output_enabled: bool | None = None,
        audio_input_enabled: bool | None = None,
        display_dimming_percent: int | None = None,
        audio_output_volume_percent: int | None = None,
        display_power_on: bool | None = None,
        attention: str | None = None,
        yaw: float | None = None,
        pitch: float | None = None,
        expect_activity: str | None = None,
        persona: str | None = None,
        canvas: int | None = None,
        said: int | None = None,
        motion: str | None = None,
    ) -> DeviceState:
        """Change some fields and notify every subscriber. Returns the new state.

        Partial by design: a face tracker reports gaze without knowing what an
        emotion is. `None` means "leave this alone", which is why gaze cannot be
        cleared - there is no such thing as looking nowhere, only looking ahead.

        A change that changes nothing does not bump the revision and notifies
        no one. Face tracking runs at 30 fps and is mostly still, so without
        that this would push thirty identical frames a second at every
        connected renderer.

        `expect_activity` makes the whole update conditional: if the activity
        is not already that, nothing happens. It exists for `busy()`, where the
        risk is stamping `idle` over a `speaking` that the device set while the
        backend was finishing up.

        Safe to call from any thread. Delivery hops onto each subscriber's own
        event loop, so a sync route handler can call this without knowing that
        the readers are asynchronous.
        """
        if activity is not None and activity not in ACTIVITIES:
            raise ValueError(f"activity must be one of {sorted(ACTIVITIES)}")
        if emotion is not None and emotion not in EMOTIONS:
            raise ValueError(f"emotion must be one of {sorted(EMOTIONS)}")
        if attention is not None and attention not in ATTENTIONS:
            raise ValueError(f"attention must be one of {sorted(ATTENTIONS)}")
        if motion is not None and motion not in MOTIONS:
            raise ValueError(f"motion must be one of {list(MOTIONS)}")
        if (
            display_dimming_percent is not None
            and not 0 <= display_dimming_percent <= 100
        ):
            raise ValueError("display_dimming_percent must be between 0 and 100")
        if (
            audio_output_volume_percent is not None
            and not 0 <= audio_output_volume_percent <= 100
        ):
            raise ValueError("audio_output_volume_percent must be between 0 and 100")
        if motion is not None:
            if motion == "sit":
                self._seated = True
            elif motion in MOVES:
                self._seated = False
            if motion in ("pickup", "drink"):
                self._holding = True
            elif motion in ("putdown", "feed", "hug"):
                self._holding = False

        with self._lock:
            if expect_activity is not None and self._state.activity != expect_activity:
                return self._state

            # Intent first, then the pose it implies, then anything posted
            # raw. A face tracker still writes `yaw` and `pitch` directly and
            # still wins, because it is reporting a measurement and the
            # controller is only reasoning - "look at the user" is a guess
            # about where the user is until something has actually looked.
            intent = Intent(
                feeling=emotion if emotion is not None else self._state.emotion,
                activity=activity if activity is not None else self._state.activity,
                attention=Attention(
                    attention if attention is not None else self._state.attention
                ),
            )
            pose = CONTROLLER.pose(intent)

            changes: dict[str, Any] = {}
            if activity is not None and activity != self._state.activity:
                changes["activity"] = activity
            if emotion is not None and emotion != self._state.emotion:
                changes["emotion"] = emotion
            if (
                audio_output_enabled is not None
                and audio_output_enabled != self._state.audio_output_enabled
            ):
                changes["audio_output_enabled"] = audio_output_enabled
            if (
                audio_input_enabled is not None
                and audio_input_enabled != self._state.audio_input_enabled
            ):
                changes["audio_input_enabled"] = audio_input_enabled
            if (
                display_dimming_percent is not None
                and display_dimming_percent != self._state.display_dimming_percent
            ):
                changes["display_dimming_percent"] = display_dimming_percent
            if (
                audio_output_volume_percent is not None
                and audio_output_volume_percent
                != self._state.audio_output_volume_percent
            ):
                changes["audio_output_volume_percent"] = audio_output_volume_percent
            if (
                display_power_on is not None
                and display_power_on != self._state.display_power_on
            ):
                changes["display_power_on"] = display_power_on
            if attention is not None and attention != self._state.attention:
                changes["attention"] = attention
                # Only when the *intent* moved. Recomputing gaze on every
                # update would stamp the controller's idea over a tracker's
                # measurement thirty times a second.
                changes["yaw"], changes["pitch"] = pose.yaw, pose.pitch
            if pose.expression != self._state.expression:
                changes["expression"] = pose.expression
            if yaw is not None and yaw != self._state.yaw:
                changes["yaw"] = yaw
            if pitch is not None and pitch != self._state.pitch:
                changes["pitch"] = pitch
            if persona is not None and persona != self._state.persona:
                changes["persona"] = persona[:32]
            if canvas is not None and canvas != self._state.canvas:
                changes["canvas"] = canvas
            if said is not None and said != self._state.said:
                changes["said"] = said
            if motion is not None:
                # Always a change: asking for the same motion again is asking
                # for it again.
                changes["motion"] = motion
                changes["moved"] = self._state.moved + 1

            if not changes:
                return self._state

            self._state = replace(
                self._state, revision=self._state.revision + 1, **changes
            )
            current = self._state
            listeners = list(self._subscribers)

        for loop, queue in listeners:
            loop.call_soon_threadsafe(_offer, queue, current)
        return current

    @contextlib.contextmanager
    def busy(
        self, activity: str = "thinking", *, attention: str = Attention.USER.value
    ) -> Iterator[None]:
        """Hold an activity for the duration of a block, then let it go.

        `attention` defaults to the person, because the overwhelming majority
        of busy blocks are a turn somebody asked for. Kai's own business - a
        scheduled task, a nightly pass - passes `self`, and the difference is
        the point: "Kai is thinking" and "Kai is thinking about something you
        said" are different things for a face to show.

        Sets `activity` on entry and returns to `idle` on exit - but only if
        nothing else has claimed it meanwhile. The device owns `speaking`,
        because it owns the speaker: if it started playing before the backend
        finished tidying up, the backend must not stamp `idle` over the top.

        The release also runs when the block raises, and when a generator using
        it is closed because the client hung up. Both matter more than the happy
        path: a request that fails and leaves the light stuck on `thinking`
        forever is worse than one that simply fails, because the device is then
        lying about what it is doing and nothing will ever correct it.
        """
        self.update(activity=activity, attention=attention)
        try:
            yield
        finally:
            # Attention returns with the activity. A face still fixed on
            # somebody a minute after the answer finished reads as staring,
            # and the resting pose is `ahead` rather than `away` because
            # looking straight ahead is attentive and looking off is not.
            self.update(
                activity="idle",
                attention=Attention.AHEAD.value,
                expect_activity=activity,
            )

    async def subscribe(
        self, *, heartbeat: float = HEARTBEAT_SECONDS
    ) -> AsyncIterator[DeviceState | None]:
        """Yield the current state, then every change to it.

        The first yield is the state as it is now, not the next change. A
        renderer that connects mid-conversation must not sit blank waiting for
        something to happen - it has a face to draw immediately.

        `None` is yielded when `heartbeat` seconds pass with no change, so the
        caller can write something and discover whether the client is still
        there.
        """
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[DeviceState] = asyncio.Queue(maxsize=QUEUE_DEPTH)
        entry = (loop, queue)

        with self._lock:
            self._subscribers.add(entry)
            current = self._state

        try:
            yield current
            while True:
                try:
                    yield await asyncio.wait_for(queue.get(), timeout=heartbeat)
                except TimeoutError:
                    yield None
        finally:
            with self._lock:
                self._subscribers.discard(entry)


def _offer(queue: asyncio.Queue[DeviceState], state: DeviceState) -> None:
    """Put a state on a queue, dropping the oldest frame if it is full.

    Runs on the subscriber's event loop. Never raises: a reader that has stalled
    is a reason to lose one stale pose, not a reason to fail the writer that was
    only reporting where somebody is looking.
    """
    try:
        queue.put_nowait(state)
    except asyncio.QueueFull:
        with contextlib.suppress(asyncio.QueueEmpty):
            queue.get_nowait()
        try:
            queue.put_nowait(state)
        except asyncio.QueueFull:  # pragma: no cover - refilled in between
            log.warning("device subscriber is not keeping up; dropped a frame")


class Touches:
    """When Kai was last touched, so she knows it on her next turn.

    A pat on the head arrives with no words. Without this her next reply would
    come from someone who did not know it had happened - the face would have
    smiled and the mind would not have noticed."""

    REMEMBERED_FOR: Final[float] = 15 * 60
    """Seconds a touch stays worth mentioning to her."""

    SETTLE: Final[float] = 2.0
    """Seconds between touches that count. A rub across the head is one pat."""

    def __init__(self, now: Any = None) -> None:
        import time

        self._now = now or time.time
        self._at: float | None = None
        self._count = 0
        self._where = "head"
        self._who = "Someone"

    def touch(self, where: str, who: str) -> bool:
        """Record a touch. False if it came too soon after the last to count."""
        now = self._now()
        if self._at is not None and now - self._at < self.SETTLE:
            return False
        if self._at is None or now - self._at > self.REMEMBERED_FOR:
            self._count = 0
        self._at, self._where, self._who = now, where, who
        self._count += 1
        return True

    def as_context(self) -> str:
        """The line for her context block, or nothing once it is old."""
        if self._at is None:
            return ""
        ago = self._now() - self._at
        if ago > self.REMEMBERED_FOR:
            return ""
        when = "just now" if ago < 90 else f"{round(ago / 60)} minutes ago"
        times = "" if self._count == 1 else f" ({self._count} times lately)"
        return (
            f"{self._who} patted your {self._where} {when}{times}, without "
            "saying anything. You felt it; it need not be mentioned unless it fits."
        )
