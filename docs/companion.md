# The companion controller

Intent in, pose out. One pure function, and it is the only thing in Kai that
knows both vocabularies.

## The line

```
Intent        what Kai decided          feeling, activity, attention
  │
  ▼           kai/companion/ — and nothing else
Pose          what a renderer draws     emotion, expression, gaze
```

An intent says **look at the person I am talking to**. A pose says
`yaw = 0.0, pitch = 0.05`.

The brain must never write the second — those are a renderer's units, and a
brain that wrote them would be tied to one body. A renderer must never guess the
first — *"the person"* is not a fact a blendshape knows.

`specs/phase-4.md` §7 asks for this **before any 3D**, because it is the
decision that lets the model, the character, the renderer and the animation
system each be replaced without rebuilding Kai's brain.

## Emotion is not expression

| | changes | example |
|---|---|---|
| `emotion` | slowly — what Kai feels | `neutral` |
| `expression` | this instant — what the face does | `lookUp` |

Neutral-while-thinking must not look identical to neutral-while-idle. A face
that holds still through eight seconds of silence reads as frozen; one that
looks up reads as working something out.

That decision belongs to **neither end**. `lookUp` is a blendshape the brain has
never heard of; *"is thinking"* is a state the renderer is not told the meaning
of. So it lives in the one place that knows both.

A *felt* emotion survives thinking — thinking and pleased should look pleased,
because the feeling is the rarer signal and the one a person reads. Only
`neutral` gives way.

## Attention is a place

```
ahead   nothing in particular — the resting pose, not an absence of one
user    the person Kai is talking to
screen  what is being worked on
self    Kai's own business — a scheduled task, a nightly pass
away    disengaged
```

`ahead` and `away` are two values on purpose: straight ahead reads as
attentive, off to the side reads as not listening, and a companion needs both.

The smallest honest piece of §10's *"Kai's house"*. A second monitor and a
physical device are named there and are not here, because nothing can tell Kai
it is at one yet.

The bus carries the word **and** the angles. They are for different readers: a
renderer needs the angles; anything reasoning about what Kai is doing needs the
word. A page showing `yaw = -0.4` cannot say whether that is a glance or a
stare.

## A tracker wins over the controller

`update()` applies the intent first and raw `yaw`/`pitch` second, and it only
recomputes the gaze when the **attention itself moved**.

An attention is a guess about where something probably is. Raw angles are a
measurement. A face tracker at thirty frames a second must not be fought by a
controller that has never looked at anything.

```python
device.update(attention="user", yaw=-0.4)  # yaw wins: -0.4
device.update(activity="speaking")  # yaw stays -0.4
```

## Who writes what

| field | produced by |
|---|---|
| `feeling` | the mood marker the model emits — **live** |
| `activity` | `device.busy()` on every turn — **live** |
| `attention` = `user` / `ahead` | `device.busy()` enter and exit — **live** |
| `attention` = `screen` / `self` / `away` | `POST /device`; nothing in-tree yet |
| `expression` | derived. **No writer, on purpose** |

The last two rows are stated rather than glossed. The bus has always been an
interface for writers that do not exist yet — there is no face tracker either —
and "the controller is fully wired" would not be true.

**`expression` has no writer** because a writer would be a second opinion about
one face. `POST /device` **refuses** extra fields rather than ignoring them:
`expression` is in every response and looks writable, and silently dropping it
would leave a caller believing it had set a face it had not — which is exactly
the disagreement the bus exists to prevent.

## What a turn looks like

```
enter busy()   activity=thinking  emotion=neutral  expression=lookUp   looking=user
mood marker    activity=thinking  emotion=happy    expression=happy    looking=user
exit busy()    activity=idle      emotion=happy    expression=happy    looking=ahead
```

Attention returns with the activity. A face still fixed on somebody a minute
after the answer finished reads as staring.

### The mood must land before the activity does

`backend/mood.py` states the rule: *"an expression that arrives a beat late is
worse than none: it reads as a delayed reaction rather than a feeling."*

Non-streaming `/chat` broke it. The mood was applied **after** `busy()`
released, and watched on the live bus one turn published:

```
thinking  neutral  lookUp
idle      neutral  neutral    ← the face returns to rest
idle      relaxed  relaxed    ← and only then brightens
```

A renderer that animates transitions plays the return to neutral *before* the
feeling — a visible flinch. The streaming path never had this: it sets the mood
the instant the marker is parsed, mid-generation.

Fixed by moving the split inside the block. The final state was correct either
way, which is why the regression test asserts the **sequence** — the only thing
a renderer actually consumes.

## Something draws it now

`GET /companion` — a placeholder renderer, added 2026-09-17 for
`specs/phase-5.md` step 6: prove the behaviour before the geometry.

```
mood marker  ->  device bus  ->  Controller.pose  ->  SVG on a page
```

It is 2D, it is a few hundred lines in `backend/companion_page.py`, and it is
meant to be replaced by a real character. **What is not meant to be replaced is
the seam it proves**: the page consumes `Pose.as_dict` and decides nothing.
`lookUp` raises the pupils there; *that Kai is thinking* was decided here, and
the renderer is never told why. So `Controller.expression` can change, or a VRM
model can replace the SVG, without either end learning about the other.

What it draws, and where each part comes from:

| on the page | from | decided by |
|---|---|---|
| brows, mouth, eye shape | `emotion` | the model's mood marker |
| pupils raised while working | `expression` | `Controller.expression` |
| pupil direction | `gaze.yaw/pitch` | `GAZE[attention]` |
| ring, dots, mouth movement | `activity` | the turn path and voice loop |
| blinking | nothing | the renderer — no bus word for eyelids |
| asleep | the stream stopping | the renderer — only a client knows |

Two things that fell out of building it, both kept:

**Six emotions, not nine.** Step 6 asks for `confused` and `excited`; neither is
in `device.EMOTIONS`, so nothing can produce them and the page will not pretend.
`tests/test_backend_companion.py` asserts the renderer covers every word the
device *can* hold, so adding one fails a test that names the file to change
rather than quietly falling back to neutral.

**The heartbeat had to become a named event.** It was an SSE comment, and
`EventSource` hides comments from JavaScript — so it proved a client was alive
and could not prove a *server* was. Killing the backend behind something that
held the socket open left this page smiling at a machine that had stopped
existing, which is the same fault as a media server reporting healthy with its
library unmounted. Liveness is now a deadline: two missed heartbeats and the
face sleeps.

## One Kai, at `/`

Added 2026-09-17. There were three links - `/chat` to talk, `/companion` to see,
`/console` to find out what was waiting - and three links is three applications,
which is the opposite of what `specs/phase-5.md` §22 asks for.

`/` composes them: the same face from `_face.py`, the same `/device/stream`, the
same chat endpoints. The pages it composes still work alone, and nothing on it
is a second implementation of anything.

Three decisions worth keeping:

**The face leads.** The design research for this was mostly a caution - *AI chat
is the loudest pattern of 2026 and the most over-applied* - and a companion that
is a chat log with a mascot beside it is a chat app. So the face is the largest
thing on the page and the conversation is its column, not the page's subject.

**The room is lit by the mood.** `--mood` is set from the same `emotion` the face
draws, and it colours the glow behind the face, the send button and the outline
of the input. Confused is faintly violet; excited warms. The state was already on
the bus, so this costs nothing and is the difference between an avatar in a page
and a page that belongs to somebody. Every emotion needs a hue, and a test fails
if one is added without one - otherwise the room silently keeps the last colour,
which reads as the page having frozen.

**One sign-in.** There is no token box. `auth.py` lets the cookie reach
`POST /chat/stream` and `POST /memory/conversations` - talking, and being
remembered - and nothing else. Approving a write and running a write tool still
demand the token itself. The box this removes is the one that caused #107.

For the machine that has the screen, `deploy/kai.desktop` opens it fullscreen
with no browser chrome; `deploy/README-kai-desktop.md` explains what a native
shell would buy later and why a page is not the architecture.

## Idle by mood, and turning her around (2026-09-29)

**Idle rhythm.** Her breathing, eye darts, look-around and weight shift were
always running; now they are paced by how she feels. `IDLE` in
`avatar/kai-avatar.js` has a row per emotion - multipliers on the CONFIG
values - and the frame loop blends toward the current one over a second or two.
Sad breathes slower and shallower, glances less and tips the head down;
excited breathes quicker and looks around more; annoyed and angry hold the gaze.
Breathing and sway run on accumulated phase, so a change of rate never jumps.
`tests/test_backend_avatar.py` fails if an emotion has no row.

**The wardrobe turns her around.** While the wardrobe panel is open, dragging
across her turns her about her own vertical axis, a full turn and on round;
double-click faces her forward again, and closing the panel turns her back the
short way. The camera does not move, so the framing, the board and the lights
stay put, and the cursor stops steering her gaze while the panel is open - the
pointer is turning her, not calling her. Touch works the same way. The turn is
added to the model's own base rotation (a VRM 0.x model is loaded already
turned to face the camera).

## What is not here

- **No action or destination.** §7 sketches `action = walk`,
  `destination = secondary_monitor`. Nothing walks anywhere yet, and an enum
  with no producer and no consumer is the defect this project keeps finding.
- **No lip sync.** `speaking` picks no viseme. Visemes follow audio, not a state
  flag.
- **No state.** The controller holds nothing, so it cannot become a second place
  the current pose lives. There is one already — the bus — and two would
  disagree, which is the "box of parts" failure `docs/device.md` is about.
