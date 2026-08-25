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
activity  idle | listening | thinking | speaking
emotion   neutral | happy | sad | angry | relaxed | surprised
gaze      { yaw, pitch }   radians, left-negative and down-negative
revision  bumped on every accepted change
```

The emotions are the **VRM standard expression presets**, which is not a
coincidence. Taking the format's vocabulary means an avatar maps an emotion
straight to a blendshape with no translation table, and a model downloaded from
anywhere already speaks it. A richer set would have to be invented, agreed, and
then implemented twice.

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
- **Nothing sets `emotion`.** Module 9 shapes tone in TOML; having the brain
  emit an emotion alongside its answer is the obvious next join, and it is a
  change to how a completion is asked for rather than to this module.
