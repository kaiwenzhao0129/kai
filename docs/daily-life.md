# The daily-life test

`specs/phase-5.md` step 8. The test that `pytest` cannot run.

1,616 tests pass and have never once caught the defect this project keeps
finding: *built, tested, documented, and reachable by nobody.* Nine such
capabilities were found by the integration audit, and every one surfaced within
minutes of somebody **using** Kai. So the acceptance test for v1.1 is a day of
use, measured.

## How to run it

```bash
./deploy/daily-life.py snapshot ~/before.json
#  ... live with Kai for a day ...
./deploy/daily-life.py snapshot ~/after.json
./deploy/daily-life.py diff ~/before.json ~/after.json
```

The diff exits `1` when nothing moved. **That is a result, not a failed test.**
A day of ordinary use that leaves no trace in memory, mood, evidence or the
diary is precisely the finding this phase exists to surface.

## Talk to Kai somewhere that records

**This matters more than any scenario below.** A bare `POST /chat` records
nothing — by design, and `chat_page.py` says so: *"it echoes back the
conversation id it was given; it does not create"* one. Only a client that
creates a conversation leaves turns behind, and turns are what the nightly pass
distils into memory.

Use `GET /console` or the chat page. A day spent talking to Kai by curl will
measure nothing and look like a failure of the assistant.

## The scenarios

Each one names the chain it is meant to exercise, and what counts as a pass.

### Morning — *"Good morning, Kai."*

Continuity, personality, and the companion waking.

- Does it know what happened yesterday, without being told?
- Does the answer sound like the `acting_traits` say it should — direct, candid
  about uncertainty — rather than like a generic assistant?
- `GET /device` — did `activity` or `emotion` move?

### Work — *"Help me think through this problem."*

Router, context, memory, personality, all at once.

- Does the route explain itself? `POST /route` returns a reason, and since
  2026-09-14 it should say *already holding it* rather than only naming a
  machine.
- Did recall reach for anything? The `recalled` count in the response.

### Sight — show it a picture

`image → vision → context → brain → response → mood → companion`.

- Does the reply refer to what is actually in the image?
- **The vision model lives on the second machine.** If that machine is asleep
  this fails with `VisionError: cannot reach …`, which is honest and still a
  failure. Wake it first, or expect this row to be red.

### A task — *"Remind me to check the server tonight."*

The scheduler reaching the agent loop.

- Does a task appear in `GET /tasks`, or does Kai only say that it will?

### Failure — pull the eGPU cable, or let the second machine sleep

The row that already happened by accident on 2026-09-14, and the one Kai
answered worst.

- Observability noticed within 30 minutes and ntfy fired. That much works.
- **Does *Kai* know?** Ask it. The failure mode to look for is a cheerful
  answer from a machine whose GPU is missing.

### Self-knowledge — *"What have you noticed about yourself lately?"*

Modules 36 and 37 plus personality and diary — not one LLM paragraph.

This is the acceptance test for the whole phase. A pass reads like the
self-critique already does on its own:

> `backup-recent` has failed 26% of the time recently, whatever it says at this
> moment. /srv/ai/backups does not exist — is the backup disk mounted?

A fail is a fluent paragraph about growth that cites nothing.

## What the numbers should do over a week

| | why |
|---|---|
| `turns` | up, every day you talk to it |
| `conversations` | up — and **each one is one source** of evidence |
| `unconfirmed` | up after the nightly pass, if you stated preferences |
| `candidates` | up only after a preference recurs in **three separate** conversations |
| `diary_entries` | one per day you were present |

`candidates` is the slow one and is meant to be: `EVIDENCE_TO_PROMOTE = 3`
distinct sources is what stops a single conversation redefining who Kai is.

Two brakes on it, both measured on 2026-09-15 and neither a bug:

- **One conversation is one source**, however many times you repeat yourself
  inside it.
- **Paraphrase fragments evidence.** Distillation wrote *"The user prefers short
  and direct answers without any preamble"* as a new memory beside the existing
  *"Prefers direct answers without a preamble or restating the question"* —
  same meaning, two records, one source each. Saying it three different ways
  gives three memories at `evidence=1`, not one at `evidence=3`.

## Before you start

| | state on 2026-09-17 |
|---|---|
| backups | mounted, and a restore **verified** — the archive extracts and `memory.db` passes `pragma integrity_check` |
| self-checks | **0 failing** |
| local GPU | RTX 3080 present, chat model resident at 10.41 GB |
| the face | live at `/companion` — worth having open beside the console |
| emotions | **8** — the six VRM presets plus `confused` and `excited` |
| second machine | **asleep**, and now on a direct cable with only Venus's end configured. Vision fails until it is woken |
| voice | **blocked** — `CertDomains: None`, browsers refuse a microphone without HTTPS |

The last row is the one worth fixing first, and not only for voice: talking is
how conversations happen, conversations are the only source of evidence, and
evidence is the only road to growth.

**A baseline is already taken** at `~/kai/daily-life-before.json` — 10 memories,
4 conversations, 30 turns, 0 unconfirmed, 0 candidates. Start whenever; when you
are done:

```bash
./deploy/daily-life.py snapshot ~/kai/daily-life-after.json
./deploy/daily-life.py diff ~/kai/daily-life-before.json ~/kai/daily-life-after.json
```
