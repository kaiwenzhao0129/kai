# Module 36 — Self-Critique

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Module 20 (observability) and nothing else. It
adds no store, no dependency and no new top-level package — see below.

---

## The problem this exists for

`specs/phase-4.md` §14, whose last line is the contract:

> Kai periodically asks *"is something wrong with how I am functioning?"* —
> errors, failed tools, slow responses, memory failures, repeated mistakes,
> model performance, GPU and VRAM, module health, scheduler health, vision and
> voice availability, user feedback.
>
> **It generates findings. It changes nothing.**

## Why this is not more checks

`checks.py` asks *"does this behaviour still hold, right now?"* — one
assertion, one verdict, this instant. That is the right shape for that question
and it has one blind spot no number of additional checks can close: **a verdict
says nothing about the run before it.**

Run against this host's real history on the day it was written, both of these
were true at once:

```
/health                                   ok, nothing failing
brain-answers                             failed 62 of the last 100 runs
node-present                              failed 62 of the last 100 runs
brain-answers-quickly                     skipped 63 of the last 100 runs
```

The first line is the one the console showed. The other three are the thirty
hours of 2026-09-13, and a check that has spent most of the last two days
unable to look at all.

`docs/observability.md` already drew this lesson once, for `/health` — a green
light stayed green through a total outage because it was wired to components
rather than to behaviour. This is the same lesson applied to *history* rather
than to wiring.

## Why it is not a new module

`docs/architecture.md` requires a new `specs/NN-*.md` to come with an argument
that nothing existing can hold the responsibility. Observability can: it
already owns *"what Kai records about its own behaviour"*, and this reads that
record back. Module 32 made the opposite argument for the console and was right
to — the difference is that this brings no new store, no new dependency, and
nothing new to own.

So: `src/kai/observability/critique.py`, a spec of its own, and no new entry in
`IMPLEMENTED`.

## Nothing is stored, and that is checkable

Findings are computed when asked. A stored finding is a stale finding — it
describes a window that has since moved — and storing them would mean a
migration, a retention policy, and a second source of truth about one history.

Which also turns *"it changes nothing"* from a promise into an assertion:
there is no write anywhere in the file, and a test reads the source to say so.

`review()` is a pure function of records rather than a method on a store, so it
runs against a fixture, a file, or a copy of production with no backend
anywhere.

## The critics

Each is a small function returning nothing when it has nothing to say. Silence
is the common case and has to be cheap, or the habit of adding one dies of
noise.

| concern | says |
|---|---|
| `could-not-look` | mostly SKIPPED — a check that cannot look is not a check that passed |
| `never-passed` | zero passes in the window — probably wrong, rather than broken |
| `fails-often` | failed ≥20% of the window, **whatever it says at this moment** |
| `flapping` | verdicts keep changing — unreliable rather than broken |
| `long-broken` | failing for over a day — a decision, not an incident |
| `stopped-running` | no longer evaluated while the others carried on |
| `generations-failing` | model calls failing outright, per model |

`could-not-look` is the one with a documented incident behind it.
`_memory_recalls_what_it_stored` called a method that never existed, reported
SKIPPED on every run, and was found by accident — *"nobody looked"*, in
`checks.py`'s own words.

Every finding carries `detail` — the most recent non-passing `observed`, which
is where the diagnosis lives. Counting told us *that* something was wrong and
threw the *what* away, and it showed: given only "62 failures in the last 100
runs" the advisor's first live run replied *"investigate why brain-answers is
failing frequently"*, which is the finding restated. Given "the check said:
every registered node is offline" it has somewhere to point.

`stopped-running` measures against the newest result of **any** check rather
than against the clock. A backend that has been off all week has not stopped
running any particular check, and saying so nine times would bury the one fact
that matters.

## Thresholds, measured rather than guessed

| | | why |
|---|---|---|
| `WINDOW = 100` | recent runs, not all-time | `tools-reachable` skipped 454 of 786 all-time and passed every one of the last hundred — tools were off for a stretch. All-time reports a problem that was fixed, which is the fastest way to teach somebody to stop reading findings. |
| `ENOUGH = 20` | below this, too young to judge | a check added today that ran twice tells us nothing, and saying so on the day somebody adds a check is when it does most harm |
| `FLAPPING = 6` | verdict changes in the window | real faults arrive in *blocks*; measured on this host the worst any check managed was **two** changes in sixty runs |

## Latency drift is deliberately absent

§14 lists *"slow responses"* and it is the obvious next critic. Measured across
this host's 807 recorded generations, the per-hundred median duration runs:

```
950, 1002, 23, 23, 61, 321, 25, 24 ms
```

Because `generations` mixes a two-token self-check probe with a full answer and
carries nothing to tell them apart. A window-over-window comparison of that is
not a signal; it is a random number generator with a severity attached.

It needs a call **kind** in the schema — a change to what is *recorded* rather
than to what is read, so it is not this file's to make. Written down rather
than shipped noisy.

## Severity does nothing

`serious | worth-looking | noted`, and they order a list. Nothing branches on
them, nothing is triggered, nothing escalates. §16 is emphatic:

```
Never:   Kai thinks something is better → Kai changes itself
```

A severity that *did* something would be the first step of that.

## Reaching a person

The endpoint is `GET /observability/critique`, and the console gets a section —
**with no button in it**, asserted by a test.

Unlike the noticed and candidate sections, the findings are server-rendered in
full. That is not an inconsistency: those two are *memories*, sentences about a
person, and the diary cookie may render this page only while it shows "status
and pending actions, never memories". A finding is a statement about Kai's own
machinery, which is what this page is for.

## What this does not do

- **It recommends nothing.** That is §15, the upgrade advisor, and it is a
  separate step on purpose: noticing and proposing are different acts, and the
  gap between them is where a person still stands.
- **It reads no GPU, no scheduler, no voice availability.** §14 lists them.
  They are not in `generations` or `check_results`, and inventing a second
  collection path here would make this a monitoring agent rather than a reader
  of the record. A check that exposes them is the cheaper way in.
