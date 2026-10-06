# Module 31 — Kai v1 Release

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on every module before it. It is the only one that
adds no capability at all — its whole job is to say what is true and stop.

---

## What a release is, here

`phase-3.md` gives a definition to hit:

> *"Kai can converse, remember, reason, use tools, execute tasks, see through a
> camera, use multiple machines and models, and recover from common failures."*

Eight claims. **The work of this module is checking them, not asserting them**,
and one of them is false. A version number attached to a claim nobody verified
is the same defect this phase kept finding — a green light wired to nothing —
and it would be a poor note to finish on.

## The eight claims, checked

| Claim | Verdict | Where |
|---|---|---|
| **converse** | true | `POST /chat`, `/chat/stream`, `/chat/voice`, `/chat/image` |
| **remember** | true | Module 5; recall on every turn, nightly distillation of settled conversations |
| **reason** | true | Module 7 plans, Module 13 runs them, Module 25 lets a conversation propose one |
| **use tools** | true, with a stated limit | Module 6; the loop runs READ tools and every write stops for a person |
| **execute tasks** | true | Module 17; a scheduled task can work an entire plan |
| **see through a camera** | false at the v1 freeze; added afterward | `POST /vision/camera` |
| **use multiple machines and models** | half | models yes; machines capable but none configured |
| **recover from common failures** | true | Module 30, nine failures induced and survived |

### The v1 camera claim, and the later addition

At the v1 freeze there was no camera, `KAI_VISION_*` was unset, and the GPU had
roughly 1.7 GB free with the chat model resident. `specs/28-vision.md` records
that measured state. On 2026-10-05 a Microdia USB camera was connected to Venus
and a post-v1 `POST /vision/camera` endpoint was added. It captures one frame
only for an explicit request, describes it, then drops the frame. It does not
run continuously. The endpoint requires a configured vision model; the normal
deployment may still refuse when the satellite is unreachable.

Kai can also be *shown* an image through `POST /chat/image`. The explicit
camera endpoint is the post-v1 addition that makes a live frame available on
request; it does not imply unattended observation.

### The one that is half

Module 12 routes by capability and Module 29 made `Priority.QUALITY` reachable,
so work *can* leave this machine. Nothing is configured to leave to:
`KAI_NODES` is unset, and the only other machine is at a different site behind a
90 ms relay and usually asleep (`docs/network.md`).

> **Updated 2026-09-14.** The other machine is now on the same LAN, 0.35 ms
> away, running Ollama, and `KAI_NODES` names it. The claim below still holds
> for a narrower reason: both nodes serve the same model, so nothing has cause
> to leave this machine. *Configured to* and *reason to* are different, and only
> the first has changed.

So: **multiple models, one machine.** Both halves are honest and only one is
claimed.

## What v1 is

Kai is an assistant that runs on hardware its owner owns. At v1 it:

- holds a conversation, by text or by speech, and remembers it
- recalls what it knows when the question is relevant, and forgets nothing it
  was told to keep
- turns a goal into a plan, works the plan, and stops for approval before
  changing anything
- uses read-only tools on its own and asks before anything else
- runs scheduled work unattended, and reports what it did
- chooses which model answers, by what the work needs
- keeps answering when its memory, its knowledge or its network is unavailable,
  and says which
- can be shown an image, and can be spoken to

And it **does not**: see on its own, act without approval, or use a second
machine.

## Freezing the architecture

Modules 0–30 are built. "Freeze" does not mean nothing changes; it means the
module sequence is finished, and further work is a *change to a released system*
rather than the next number in a list.

Concretely, after this: no `specs/NN-*.md` for a new module unless the thing
genuinely does not fit any existing module's responsibility. The specs stay as
the record of why each part is the shape it is, which is the thing that made
this phase possible — six of the nine Phase 3 modules turned out to be already
built, half-built, or blocked, and only the specs and the code said so.

## Requirements

- A test that asserts each true claim end to end, so the release notes cannot
  quietly stop being true. A claim in prose rots; a claim with a test does not.
- The original false camera claim was asserted as false at the v1 freeze. A
  later camera addition updates the test to assert the new on-demand behavior.
- Version becomes `1.0.0` in `pyproject.toml` and `kai/__init__.py`, and the one
  test that hardcodes `0.1.0` is updated with it.
- `README.md` says what v1 is and what it is not. Its status section currently
  claims modules 0–21, which stopped being true nine modules ago.
- `docs/architecture.md` records that the sequence is complete.

## Non-goals

- **No new capability.** If this module adds a feature it has failed.
- **No making a claim true by redefining it.** Being shown an image is not
  seeing through a camera.
- **No version other than what the claims support.** `1.0.0` says the shape is
  settled and the documented behaviour is the real behaviour; it does not say
  finished.

## Tests

- Converse: a question is answered, and the reply names the model that answered.
- Remember: a turn is recorded in a conversation and reaches the next prompt.
- Reason: a goal becomes a stored plan with ordered steps.
- Tools: a READ tool runs unattended; a write stops for confirmation.
- Tasks: a scheduled task runs on a tick and records the attempt.
- Recover: the memory store dies and the answer still arrives, marked degraded.
- Models: two models and one machine route differently by task kind.
- **Sight: asserted absent** — no camera device, and the image path refuses
  without a vision model, with a reason.
