# Module 35 — The Companion Controller

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on the device state bus (Module 4) and the mood
layer. Needs no 3D, no renderer, and no new dependency — which is the point.

---

## The problem this module exists for

`specs/phase-4.md` §7 asks for this **before any 3D**, and says why:

> This is the decision that lets the LLM, the character model, the renderer and
> the animation system each be replaced without rebuilding Kai's brain — so it
> is worth designing slowly and is the first thing to get right in this half of
> the plan.

Before this, the brain wrote `emotion` straight onto the device bus and a
renderer read it. That works for one field and does not extend. The moment Kai
needs to *look at something*, the brain would be writing **radians** — a
renderer's coordinates — and Kai's mind would be tied to one body.

## The line, which is the whole module

```
Intent        what Kai decided          feeling, activity, attention
  │
  ▼           the controller, and nothing else, knows both
Pose          what a renderer draws     emotion, expression, gaze
```

An intent says **look at the person I am talking to**. A pose says
`yaw = 0.0, pitch = 0.05`.

- The brain must never write the second. Those are a renderer's units.
- A renderer must never guess the first. *"The person"* is not a fact a
  blendshape knows.

`kai/companion/` is a **pure function** and imports nothing from Kai but its
own models. There is a test asserting it, because the way this boundary dies is
somebody importing the device bus "just to read the current state", at which
point the separable function is a method on the thing it was meant to be
separable from.

## Why it is a module and not part of the backend

`backend/device.py` is in the backend because it is ephemeral fan-out with no
domain logic. This is the opposite: all decision, no state. What a companion
*does* with what it feels is domain logic, and keeping it out of the backend is
what lets it be tested without a backend, a model, or a renderer.

## Emotion is not expression

Two fields, and the reason there are two:

| | changes | example |
|---|---|---|
| `emotion` | slowly — what Kai feels | `neutral` |
| `expression` | this instant — what the face does | `lookUp` |

Neutral-while-thinking must not look identical to neutral-while-idle. A face
that holds still through eight seconds of silence reads as frozen; a face that
looks up reads as working something out.

Deciding that belongs to **neither end**: `lookUp` is a blendshape the brain has
never heard of, and *"is thinking"* is a state the renderer is not told the
meaning of.

A *felt* emotion survives thinking — a Kai that is thinking and pleased should
look pleased, because the feeling is the rarer signal and the one a person
actually reads. Only `neutral` gives way.

## Attention is a place, not an angle

```
ahead   nothing in particular — the resting pose, not an absence of one
user    the person Kai is talking to
screen  what is being worked on
self    Kai's own business — a scheduled task, a nightly pass
away    disengaged
```

`ahead` and `away` are two values on purpose: looking straight ahead reads as
attentive, looking off reads as not listening, and a companion needs both.

This is the smallest honest piece of §10's *"Kai's house"*. A second monitor and
a physical device are named there and are **not** here, because nothing can
currently tell Kai it is at one.

The bus carries both the word and the angles, because they are for different
readers: a renderer needs the angles, and anything reasoning about what Kai is
doing needs the word.

## A tracker still wins

`update()` applies the intent first and raw `yaw`/`pitch` second, and the gaze
is only recomputed when the **attention itself moved**.

An attention is a guess about where something probably is; raw angles are a
measurement. A face tracker reporting thirty frames a second must not be fought
by a controller that has never looked at anything — and recomputing on every
update would stamp the guess over the measurement continuously.

## Producers and consumers, stated exactly

This repository has found nine instances of *built, tested, documented, and
wired to fewer places than the claim implied*, so:

| field | produced by |
|---|---|
| `feeling` | the mood marker the model emits — **live** |
| `activity` | `device.busy()` on every turn — **live** |
| `attention` = `user` / `ahead` | `device.busy()` enter and exit — **live** |
| `attention` = `screen` / `self` / `away` | `POST /device`, and nothing in-tree yet |
| `expression` | derived. **No writer, on purpose** |

The last two rows are not an oversight. The bus has always been an interface
for writers that do not exist yet — there is no face tracker either — and the
honest claim is the table, not "the controller is fully wired".

`expression` has no writer because a writer would be a second opinion about one
face. `DeviceUpdate` therefore **refuses** extra fields rather than ignoring
them: `expression` is in every response and looks writable, and silently
dropping it would leave a caller believing it had set a face it had not.

The consumer is `/device/view`, which now names where Kai is looking instead of
printing only radians — a page showing `yaw = -0.4` cannot say whether that is a
glance or a stare.

## What this module does not do

- **No action, no destination.** §7's intent sketch has `action = walk` and
  `destination = secondary_monitor`. There is no desktop presence to walk
  anywhere, and an enum with no producer and no consumer is the exact defect
  this project keeps finding. They arrive with the thing that moves.
- **No lip sync.** `speaking` does not pick a viseme. Visemes are driven by
  audio, not by a state flag, and claiming one here would be a face that mouths
  nothing.
- **Nothing is persisted.** The controller holds no state at all, so it cannot
  become a second place the current pose lives — there is already one, and two
  would disagree.
