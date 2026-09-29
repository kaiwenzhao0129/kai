# The device state bus

What the physical device is doing, and how everything that expresses it stays in
agreement.

## The problem it solves

`docs/companion-device.md` puts it plainly: a voice device with no visible state
is unusable, because you cannot tell whether it is listening, thinking, or
broken. Every design answers that the same way — an LED ring that changes
colour, a head that turns toward you, an avatar whose gaze follows you.

Those are three renderings of one fact, not three features. Built as three
features they drift: the screen looks left while the servo looks right, the
light says listening while the avatar is mid-sentence. **A device whose parts
disagree reads as a box of parts.** One that agrees reads as a creature.

So there is one state, and everything reads from it.

## The state

```
activity    idle | listening | thinking | speaking
emotion     neutral | happy | sad | angry | relaxed | surprised
expression  a VRM expression preset — derived, never posted
attention   ahead | user | screen | self | away
gaze        { yaw, pitch }   radians, left-negative and down-negative
revision    bumped on every accepted change
```

`expression` and `attention` arrive from the **companion controller**, which is
the only thing that knows both Kai's vocabulary and a renderer's. An emotion is
what Kai feels and an expression is what the face is doing this instant; an
attention is a place and a gaze is that place in radians. See
[companion.md](companion.md) — the argument for the split is that it is what
lets the renderer be replaced without touching the brain.

`expression` has no writer, on purpose: a writer would be a second opinion about
one face. `POST /device` refuses extra fields rather than ignoring them, so a
caller that tries hears about it.

The emotions are the **VRM standard expression presets**, which is not a
coincidence. Taking the format's vocabulary means an avatar maps an emotion
straight to a blendshape with no translation table, and a model downloaded from
anywhere already speaks it. A richer set would have to be invented, agreed, and
then implemented twice.

`said` (2026-09-29) is the id of the newest line Kai said unprompted
(`speak_up`, `backend/speakup.py`); a page that sees it move fetches
`GET /device/said`. Its one writer is that action.

`canvas` (Track B) is the revision of the board beside the avatar
(`kai/canvas/`). Only the number is carried: a page that sees it move fetches
`GET /canvas`, so three notes never ride a 30 fps gaze stream. Its one writer
is the canvas.

## Endpoints

| | |
|---|---|
| `GET /device` | what it is doing now |
| `POST /device` | change some of it |
| `GET /device/stream` | server-sent events: current state, then every change |
| `GET /device/view` | a page that watches the stream, for people |

Updates are **partial**, because the writers are partial. A face tracker reports
gaze and knows nothing about emotion; the voice loop reports that it started
listening and knows nothing about gaze. Requiring a whole object would mean
every writer reading first, and two writers racing to overwrite each other with
stale fields.

```bash
curl -X POST localhost:8765/device -d '{"activity":"listening"}'
curl -N localhost:8765/device/stream
```

## Three things that are deliberate

**The stream opens with the current state**, not the next change. A renderer
that connects mid-conversation has a face to draw immediately, and `idle` would
be a lie if Kai is mid-sentence.

**A change that changes nothing is not a change.** Face tracking runs at 30 fps
and is mostly still. Without that check the bus would push thirty identical
frames a second at every connected consumer — most of a frame budget spent
saying nothing.

**Nothing is persisted.** Device state describes the present tense. After a
restart the honest answer is `idle`, because nothing is listening and nothing is
being said; a value recovered from disk would be a claim about a world that no
longer exists. This is the exact opposite of memory, which exists to survive
restarts.

## Why the subscribers are asynchronous

The first version of this module used a blocking generator and a condition
variable, matching the style of `/chat/stream`. That was wrong, and the way it
was wrong is worth recording.

The backend serves sync routes on a threadpool. A chat stream borrows a thread
and gives it back when the answer ends. A *device* stream never ends — so each
subscriber would hold a worker thread for the entire life of the connection, and
enough of them would exhaust the pool and stop the backend answering anything at
all. A bus whose failure mode is "the whole service hangs" is the wrong bus for
the thing every other part depends on.

Subscribers now each hold an `asyncio.Queue`, and `update()` hands frames to
them with `call_soon_threadsafe`, so a sync route handler can post a change
without knowing that the readers are asynchronous. Queues are bounded: a
subscriber that stalls loses its **oldest** frames, because this is state rather
than events and the freshest value is the only one that matters.

## The view

`/device/view` is the first consumer, and deliberately the dullest one. It draws
no character, has no opinion about how a mood should look, and will not ship on
the device. It exists for two reasons.

The bus argues that a device with no visible state is unusable. That applies to
the bus itself: a stream of frames nobody can see is exactly as hard to debug as
a light that never comes on.

And it is the only thing that exercises `/device/stream` over real HTTP — see
below for why the tests cannot. Verified in a browser against a running backend:
the first frame is the current state, changes arrive live, a repeated value
sends nothing, and a chat request shows as `thinking` and releases afterwards.

When the connection drops it says `reconnecting` and turns the activity red
while **keeping** the last known pose. Blanking would lose information; showing
a stale pose confidently is the failure this whole module exists to prevent.
`EventSource` reconnects on its own, which is most of why the stream is SSE
rather than a WebSocket — the one thing it will not do is tell you it is trying.

## Where the emotion comes from

The model, when `KAI_BACKEND_MOOD` is on. It is the only thing that knows
whether an answer is an apology or good news, so it is asked: every reply
begins with a marker like `<happy>`, which the backend strips and turns into a
`device.update(emotion=...)`.

**The format was measured, not chosen.** Asking qwen3:14b on the runtime host
for `<mood>happy</mood>` scored **2 out of 8**. The failures were the useful
part — every one still signalled a mood, in its own spelling:

```
<neutral> To find out what graphics card...
<sad>That sounds really frustrating...
<relaxed>Imagine sitting by a quiet lake...
```

Asked instead for the shape it already wanted to produce, the same model scored
**12 out of 12**. That is the difference between a feature that works and one
that half works, and it cost one measurement to find.

**The marker never reaches a client.** It is stripped for whole answers and
mid-stream. Clients predate it — the desktop UI, the phone, anything reading
`/chat` — and cannot be expected to strip what they were not written to expect.
A user who sees `<happy>` in a reply is looking at a bug.

**Mid-stream, the mood is set as early as it can be known**, not at the end. The
face should change as Kai starts speaking; an expression that arrives a beat
late reads as a delayed reaction rather than a feeling. That is also why this is
not a second classification call, which would leave the answer path untouched
but could only run once the answer already existed.

**Off by default**, and not from doubt that it works. Turning it on adds an
instruction to *every* system prompt, telling the model to lead each reply with
a judgement about its own tone. Twelve samples say that is harmless; twelve
samples is not many, and what is being risked is the quality of every answer Kai
gives. Against that, the benefit today is a field on a debug page. Turn it on
with the avatar, when there is a face for it to move, and judge the two
together.

## Testing it

The bus is tested directly under `asyncio.run`, not through HTTP. `TestClient`
serialises every request through a single portal, so an open stream blocks the
POST that would change anything and the test deadlocks rather than failing. The
logic lives in `kai/backend/device.py`; the HTTP layer is asserted from the
OpenAPI schema.

## What is not here yet

- **No real consumers.** The avatar renderer and the ESP32 firmware both read
  this, and neither exists; `/device/view` is a debug page, not a face. The bus
  is built first because it is the piece that is painful to retrofit — a
  renderer written against an ad-hoc source has to be rewired later, and by then
  there are two of them.
- **Gaze has no source.** Face tracking is a separate process that does not
  exist yet; until it does, `yaw` and `pitch` only move when something POSTs
  them.
- **`KAI_BACKEND_MOOD` is off.** See above — it is waiting on something that
  can render an expression, not on evidence that it works.
