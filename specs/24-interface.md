# Module 24 — Unified API / Interface Layer

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 22 and 23, which are built. It needs
routing to exist before it can insist that everything uses it, and it needs the
runtime to hold the thing it introduces.

---

## The problem this module exists for

[`phase-3.md`](phase-3.md) asks for a consistent interface across chat, voice,
vision, tools and automation, and says the upper layers must not need to know
which machine served a request.

The HTTP surface is already consistent, and it is worth saying so before
proposing to change anything. There is one error translator that every route
shares, one auth middleware with a documented exemption list, response models on
almost every endpoint, and `/status` reads its module list from `__main__`
rather than keeping a second copy. None of that needs fixing.

What is inconsistent is a layer down.

### There are six doors to "ask Kai something", and one of them routes

Module 22 gave Kai a working router and connected it to the chat path and the
orchestrator's step execution. It said so explicitly, and stopped there. Every
other path that asks a model for an answer still goes straight to whatever
`Config.brain` named at startup:

| Where | What it asks for | Routes? |
|---|---|---|
| `routes/chat.py` | the user's question | **yes** |
| `backend/orchestrator.py` step execution | one step of a run | **yes** |
| `backend/orchestrator.py` `_draft` | breaking a goal into steps | no |
| `routes/plans.py` | breaking a goal into steps | no |
| `routes/memory.py` | summarising a conversation | no |
| `backend/nightly.py` | writing and summarising the diary | no |
| `observability/checks.py` | the self-check | no |

The orchestrator is the sharp version of this: **it routes its steps and not its
drafting**, in one class. Two calls, two answers to the same question, and
nothing in the code says why.

This is not a style complaint. Module 12's rules exist to make these come out
*differently*: summarising a conversation is `CLASSIFICATION` — short,
structured, high-volume, `prefer_small=True`, wanting the smallest model that
works. Drafting a plan is the opposite. Sending both to the one configured model
is not a neutral default; it is the router being right and unconsulted, which is
the exact defect Module 22 was written to end and left half-finished.

### Voice and vision are utilities, not ways in

`POST /speech/transcribe` returns text and stops. `POST /vision/describe`
returns a description and stops. Nothing carries either into a conversation.

So every surface that wants to talk to Kai by voice has to know the pipeline —
transcribe, then chat, then speak — and implement the stitching itself. There is
currently one such surface, the desktop client, and it implements four endpoints
of roughly ninety and cannot do voice at all. Module 27 will add a second, and
if the stitching lives in the caller it will be written a second time.

"Give everything a consistent interface" means the way in does not depend on the
modality the input arrived as.

### And the part that is already solved

*"The upper layers must not need to know which machine"* is, for models,
finished. Module 22's router picks the node and the caller never learns which
one. This module does not revisit it; it extends the same property to the
callers that never got it.

## What this module builds

**One entry point that answers a question, used by every caller.**

`backend/interface.py`. Not a new capability — a door in front of the ones that
exist, so there is one implementation of "assemble the context, pick a model,
run the tools, record the turn, say what happened".

1. Every caller states **what kind of work it is** in Module 12's vocabulary,
   and gets routed accordingly. Stating it is the caller's job because the
   caller is the only thing that knows; choosing the model is not.
2. Non-text input is turned into text by the module that already does that —
   `Speech` for audio, `Vision` for an image — and then follows exactly the same
   path. One way in, whatever it arrived as.
3. One response envelope, carrying what was said, which model said it, why that
   model, and what it used.
4. `routes/chat.py` becomes the thin adapter its own docstring already claims to
   be: *"traffic control, not intelligence."* Today it holds the only copy of
   the answer path, which is why nothing else has one.

The rule that keeps this from becoming Module 25: **this module moves callers
onto one door and does not change what is behind it.** The agent loop is
untouched, the write policy is untouched, and no caller gains an ability it did
not have.

## Requirements

- One callable that takes a request and returns an answer, holding the assemble
  → route → run → record path exactly once.
- Every one of the six callers above uses it, each naming its own `TaskKind`.
  Summarisation is `CLASSIFICATION`; drafting is `REASONING`; a chat message is
  classified as Module 22 already classifies it.
- Audio and an image are accepted as input and converted through `Speech` and
  `Vision` before following the identical path. A deployment with neither
  configured refuses those inputs with a clear reason and keeps serving text.
- The response says which model answered and why, on every path — not only on
  the chat route, which is the only one that reports it today.
- The self-check keeps asking the *configured* brain rather than a routed one,
  and the reason is written down: it exists to answer "is the thing in the
  config actually working", and routing it would make a green check mean
  something else.
- No endpoint changes shape. `routes/chat.py` keeps its request and response
  models, and the desktop client keeps working untouched.

## Non-goals

- **Not the agent loop.** Module 25 owns `INPUT → … → RESPOND`, and the two
  questions `docs/planner.md` and `docs/tools.md` leave open — scoped approval
  and READ-only execution — are answered there, deliberately, or here by
  accident. Nothing in this module may widen what the loop is allowed to do.
- **Not the voice pipeline.** Module 27 owns microphone, VAD and TTS. This
  accepts a recording that already exists and hands it to Module 4.
- **Not the vision pipeline.** Module 28 owns perception. This hands an image to
  Module 8.
- **No new autonomy, no new endpoint that acts.** The permission gate, the
  confirmation tokens and the READ-only loop are untouched.
- No change to any module behind the door.

## Tests

- Every caller that asks for an answer goes through the one entry point, and a
  test fails if a new direct call to `brain.ask` appears in the backend.
- Summarising routes as `CLASSIFICATION` and drafting as `REASONING`; given a
  registry with a small and a large model, they land on different ones.
- Audio input is transcribed and answered; an image is described and answered;
  both follow the same path as text and report the same envelope.
- Audio with no speech backend, and an image with no vision backend, refuse with
  a reason rather than failing obscurely.
- The self-check still asks the configured brain, and a test says why.
- `POST /chat` and `POST /chat/stream` return exactly what they returned before,
  including the route on the reply.
