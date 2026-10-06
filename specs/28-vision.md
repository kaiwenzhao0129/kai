# Module 28 — Vision System

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 8 and 24, both built.

---

## Update — camera available, PC-only workload-gated observation (2026-10-06)

A Microdia USB camera (`0c45:6360`) is connected to Venus. Camera requests use
only `gaming-pc`'s Ollama; missing workload status, busy foreground apps, a
sleeping PC, or missing model refuses capture before opening the device. There
is no fallback to the Venus GPU. An optional live observer takes one frame per
interval while the PC reports idle, drops each frame after inference, and keeps
only the latest text in RAM. The Windows foreground workload agent is in
`deploy/windows/`; see [`../docs/vision.md`](../docs/vision.md) for install and
policy.

## Continuous recognition is bounded and ephemeral

The owner explicitly requested automatic observations on 2026-10-06, reversing
the earlier one-shot-only decision. The safeguards are part of the feature:
camera inference is remote-only on `gaming-pc`; unknown PC workload or Ollama
status fails closed; a Windows foreground monitor pauses for photo/video
editors and GPU-heavy work; observations have a minimum 30-second interval;
frames are dropped, and only the latest description is kept in RAM. Live mode
remains off by default in source configuration and is enabled only on the
owner's Venus runtime.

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

- No identity recognition, inferred intent, or scene history. Observations
  describe only visible people/objects/activity in a single frame.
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
