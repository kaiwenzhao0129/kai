# Module 28 — Vision System

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 8 and 24, both built. The rest of what
`phase-3.md` asks for is gated on hardware that does not exist — see below,
where the gate is stated rather than worked around.

---

## Update — camera available, one-shot input added (2026-10-05)

A Microdia USB camera (`0c45:6360`) is now connected to Venus. The backend adds
`POST /vision/camera`, which captures one frame only for an explicit request,
passes it through Module 8, and drops it. It does not implement continuous
frame processing, detection, or temporal context. The configured satellite
vision model is currently unreachable from Venus; an in-memory smoke test using
the local `moondream` model succeeded. See [`../docs/vision.md`](../docs/vision.md).

## The continuous pipeline this module is asked for remains deferred

[`phase-3.md`](phase-3.md) asks for Module 8 expanded into a perception
pipeline:

```
Camera -> Frame Processing -> Detection -> Scene Understanding
       -> Temporal Context -> Kai
```

Three facts, each checked on this machine on 2026-09-05 rather than assumed:

**There is no camera.** `/dev/video*` matches nothing. The roadmap calls it *"the
planned camera hardware"*, and planned is what it still is.

~~**There is no room for a second model.**~~ **Resolved 2026-09-14, by
routing rather than by force.** It was true of *this* GPU — 12,288 MiB with
10,523 MiB held by `qwen3:14b`, about 1.7 GB free — and it stopped being true of
the system when a second machine joined the LAN with 16 GB and nothing resident.
`KAI_VISION_MODEL=qwen2.5vl:7b` with `KAI_VISION_BASE_URL` pointing at that node
is the live configuration; Kai can see, and the 3080 keeps the chat model
throughout. Measured in [`../docs/vision.md`](../docs/vision.md).

**Continuous description would break Module 8's central promise.** That module
ends its cost note with the sentence that decides this: *"Kai does not make that
trade silently: nothing here runs unless somebody sends an image."* A pipeline
that describes frames from a camera runs the vision model when **nobody** sent
anything.

The VRAM half of that objection died with the second node — frames described on
another card evict nothing here. **The promise half did not.** Running a model
because a camera exists, rather than because a person asked, is the trade Module
8 refuses to make silently, and it is still refused on a machine where it has
become cheap. Cheap and unasked-for are different arguments, and only the first
one changed.

It also runs into the other thing Module 8 decided: images are read, described
and dropped, because *"a vision system that retains every image it is shown is a
surveillance archive with a helpful interface."* Temporal context means keeping
a history of what was seen. That is a defensible thing to want and it is a
reversal of a deliberate privacy decision, so it needs its own argument and its
own module — not a line item in a pipeline diagram.

**So this module does not build the pipeline, and says why in the code.** What
would unblock it is a camera, and enough VRAM to hold both models — which means
a second machine, which is Module 29. The dependency runs the other way round
from how the roadmap orders it.

## What is missing and can be built

The same gap Module 27 just closed for voice, in the same place, left by the
same module.

Module 24 built `Interface.from_image` and exposed it nowhere. `grep` finds no
caller outside the file that defines it. So an image is still a utility rather
than a way in: `POST /vision/describe` returns a description and stops, and
nothing carries it into a conversation.

## What this module builds

**`POST /chat/image`.** An image, an optional question, one round trip, and the
turn is the same turn everything else is — same context, same routing, same
tools, same conversation.

### The question goes to the model that can see

`Vision.describe` already takes a prompt that overrides its built-in one,
*"which is how a caller asks a specific question — 'which of these is the
error?' — rather than getting a general description and reading it themselves."*

So the person's question is asked of the vision model, against the pixels, and
the observation it returns becomes context for the ordinary chat turn. A generic
description followed by a chat model reasoning about that description would lose
exactly the detail the question was about.

### The cost, stated rather than hidden

An image evicts the chat model and answering afterwards loads it back: roughly
seven seconds each way on this machine. That is the trade Module 8 refuses to
make silently, and this module inherits the refusal — nothing here runs unless
somebody sends an image, and the reply says what was seen so the cost bought
something visible.

## Requirements

- `POST /chat/image`: multipart image upload, an optional `prompt`, and the
  fields `POST /chat` accepts — `conversation_id`, `use_tools`, `recall`.
- The question, when there is one, is passed to `Vision.describe` as its prompt.
- The observation reaches the chat turn as context, not as the user's words: it
  is what Kai saw, not what the person said.
- The reply carries `saw` — the description, the digest, and the source — for
  the same reason a voice reply carries `heard`. A model that misread a
  screenshot and answered confidently is indistinguishable from one that read it
  correctly and is wrong, unless you can see what it thought it was looking at.
- A host with no vision model refuses with the reason Module 24 already writes,
  and keeps serving text. It must not 500.
- The same size and format limits Module 8 already enforces, imported rather
  than restated.
- `POST /vision/describe` is unchanged.

## Non-goals

- **No camera capture, no frame processing, no detection, no temporal context.**
  Blocked on hardware and on VRAM, and the last of them reverses a privacy
  decision. All three reasons are recorded above so the next session does not
  rediscover them.
- **No image retention.** Module 8 drops the bytes and keeps a digest. Nothing
  here changes that.
- **No second vision model, no new dependency.**
- **No change to `/chat`, `/chat/voice`, or `/vision/describe`.**

## Tests

- An image with a question is answered, in one request, and the question reaches
  the vision model rather than only the chat model.
- An image with no question is still answered.
- The reply carries what Kai saw.
- A voice turn and an image turn record into a conversation the same way, and a
  plan proposed during either belongs to it.
- A host with no vision model refuses with a clear reason rather than a 500, and
  typing still works.
- `POST /vision/describe` still returns only a description.
