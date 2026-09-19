# Observability

Module 20. What Kai did, which model did it, and whether Kai still works.

Specification: [`specs/20-observability.md`](../specs/20-observability.md).

## The gap it closed

Three places already knew part of the story and none joined up. `/governance/audit`
had the actions, `/runs` had the intentions, `/nodes` had the machines.
[`governance.md`](governance.md) stated the consequence: *an auditor looking at a
`write_file` in the log cannot tell which run asked for it.*

Now they do join. One trace id, set at the boundary and carried out of band,
stamped on every audited action and every generation:

```bash
curl localhost:8000/observability/traces/run:c4807adf
```

```
generations (5):
   qwen3:14b      900ms   12 tok      <- the plan draft: this is the "why"
   qwen3:14b      300ms    5 tok
   qwen3:14b      200ms    4 tok
   qwen3:14b      300ms    6 tok
   qwen3:14b      400ms    7 tok
tool calls (2):
   allowed  read_file    read    0.4ms
   allowed  write_file   write   1.1ms
```

## Why a context variable

The join has to reach code that never asked for it. `ToolManager.execute`
records an action and has no idea which run wanted it — giving it one would mean
a `trace` parameter on the tool manager, the agent loop, every route, and
eventually on `Tool.run`. That is a large change to many signatures for a value
none of them use.

A `ContextVar` carries it instead. Set it once, and anything underneath reads it
without having been told.

**The one place it does not follow:** `ContextVar` values do not propagate into
`ThreadPoolExecutor` workers, and the governor runs tools in a pool. That is why
`Governor.run` reads the trace in the *calling* thread before submitting.
Anything else that moves work to a thread must do the same. Asyncio tasks do
inherit it, which is what makes request-scoped tracing work at all.

## A run's trace is its own value, not its id

`run:c4807adf`, not `run:5`. This looks like a detail and is not.

The plan is drafted **before** the run exists, and that draft is the generation
that answers *why Kai did this*. A key derived from the run id cannot cover it —
there is no id yet. A key minted first covers everything.

This was caught by running it: the first version used `run:{id}` and orphaned
exactly one generation per run, every time, and it happened to be the most
important one. `tests/test_observability.py` pins it.

## Generations

`Completion` always carried the model, the duration, the token count and the
backend's own prompt measurement, and every one was discarded once the response
was sent. "Which model answered, and is it getting slower" had no answer.

```bash
curl localhost:8000/observability/generations
curl 'localhost:8000/observability/generations?model=qwen3:14b'
```

The brain does **not** import this module. It takes an observer callable — the
same shape memory uses for its summariser and the diary for its sources — and
the backend wires `Recorder.observe` in. `docs/architecture.md` forbids the
brain importing anything that records for the same reason it must not import
memory.

Recording never raises. Measurement that can break the thing it measures is a
liability, and a lost data point is a far smaller problem than a lost answer.

## The dashboard

```bash
curl localhost:8000/observability
```

Everything Kai knows about its present tense, assembled from the parts that
already knew it: whether it is stopped, memories held, runs active and runs
waiting on a person, calls in the last minute, per-model call counts and
latency, node status, and the latest result of every behavioural check.

It deliberately **does not probe the nodes** — a dashboard that health-checks the
world on every render turns a dead node into a slow page, the same reason
`GET /nodes` does not.

## Self-evaluation

```bash
curl -X POST localhost:8000/observability/checks/run
curl -X POST 'localhost:8000/observability/checks/run?name=memory-recall'
```

A unit test asks whether a *function* behaved. These ask whether *Kai* behaved,
which is a different question with different failure modes: a model swapped for
a smaller one, a system prompt edited, an embedding model changed underneath a
memory full of vectors from the old one. No unit test notices any of those,
because nothing about the Python changed.

| check | what breaks silently without it |
|---|---|
| `brain-answers` | the model backend is up but returning nothing |
| `personality-reaches-model` | the prompt is assembled far from where it is used |
| `memory-recall` | an embedding model changed under existing vectors |
| `tools-reachable` | the registry is empty and nothing says so |
| `writes-need-confirmation` | **the invariant the whole tool system rests on** |
| `node-present` | every machine is offline |
| `backup-recent` | the backup disk is unmounted and nothing is being written |

Three verdicts, not two. `skipped` exists because a check reporting FAIL when it
was never able to look is worse than one that says nothing — it trains people to
ignore red.

A check that raises is a FAIL, not an exception. The suite exists to report on a
system that may be broken, so it has to survive one.

## `/health` knows what the checks know

Two questions, and they are different: are the runtime's components alive, and
does the assembled thing still behave. `/health` used to answer only the first,
on the reasoning that the second costs a generation and belongs here.

**An incident proved that wrong.** On 2026-09-12 the eGPU dropped off the USB4
bus, Ollama exited, and Kai could not answer anything for thirty hours.
`brain-answers` failed every thirty minutes throughout and ntfy delivered every
one. `/health` returned `ok` the entire time, because no *component* had died —
every background thread was running perfectly, with nothing to run against.

`HealthResponse` already had the argument written down: *"A green light wired
to nothing is worse than no light, because it is believed."*

So it now reports both, in separate fields because they answer separate
questions, and both feed `status`:

```json
{
  "status": "degraded",
  "failing": [],
  "checks_failing": ["brain-answers", "node-present"],
  "failing_since": "2026-09-12T10:31:07-07:00",
  "stale": null
}
```

It stays cheap and still contacts no model: `latest_checks` is one indexed
query over results already on disk. And it never raises — a health check that
500s because its own store is unavailable has answered the question in the
least useful way possible.

### Watching the watcher

`stale` is set when the self-checks have themselves stopped running. A check
that has not run is not a check that passed, and frozen results would report
yesterday's health forever.

Three times the interval, so an ordinary restart does not trip it. Having
*never* run is not stale — a fresh install legitimately has no results, and
reporting that as broken is how a red light gets ignored. `KAI_SELF_CHECK_MINUTES=0`
disables the alarm with the suite, because complaining that a thing you
switched off is not running is noise.

**A check has to be able to fail.** `writes-need-confirmation` could not, for a
while. It called a write tool with no arguments and treated any exception as
proof, reasoning that a refusal is a refusal — but a call with no arguments is
rejected for a missing parameter and never reaches the confirmation gate, so
what it actually proved was that `write_file` needs a `path`. The gate could
have been deleted outright and the dashboard would have stayed green. It now
sends arguments the tool accepts and requires that *specific* refusal; any
other one is reported as an unverified invariant, because an invariant nobody
checked and one that holds must not look the same on a page people read to find
out whether something is wrong.

The arguments it sends name nothing real (`kai-confirmation-probe`), so on the
day it does find something, path confinement stops the write a second time. A
check that proves writes are gated by making one is a check that damages the
machine exactly when it is right.

**These are slow, need a live model, and never run inside `pytest`.**

### They run on a schedule

The checks and the task engine both existed and were never introduced. Kai's
model server went down after a reboot and stayed down for **twenty-five hours**;
the only reason anybody found out was somebody logging in for an unrelated
reason, while `brain-answers` sat there able to detect it in under a second with
nothing ever calling it.

So the backend now seeds a task:

```bash
KAI_SELF_CHECK_MINUTES=30      # 0 disables it
```

Two properties are deliberate.

**Created only if absent, never reconciled.** Configuration decides the interval
a task *starts* with; from then on the task is yours. Disable it, reschedule it,
change its action — Kai will not put it back or argue, because a setting that
silently re-enables something you turned off is a setting nobody can trust.
Deleting is the exception: a deleted task is absent, so it returns on the next
restart. Disable it to keep it gone.

**The first run is deferred by a minute.** An interval task normally fires
immediately, and for this one that would be wrong: a health check running during
startup measures a system that is still starting, and a boot-time `FAIL` on
every restart is precisely the habit that teaches people to ignore red.

A minute, not a full interval. The first version waited the whole interval on
the strength of a "cold models take ~50 s to load" figure that turned out to be
wrong — it is ~7 s, measured twice. Waiting half an hour for the first health
signal was buying safety at a price that was never real.

`POST /tasks/{id}/run` is there if you want it sooner.

It gets one retry attempt, not three. A failing check is the *result*, not an
error to retry; retrying "the model did not answer" with backoff would record
the same finding three times and delay it by three minutes.

### How long has it been broken

```bash
curl localhost:8000/observability | jq '{checks_failing, failures}'
```

```json
{
  "checks_failing": 2,
  "failures": [
    {"name": "brain-answers",
     "observed": "ollama at qwen3:14b is configured and not answering",
     "since": "2026-08-28T17:50:05Z"},
    {"name": "node-present",
     "observed": "every registered node is offline",
     "since": "2026-08-28T17:50:05Z"}
  ]
}
```

`since` is the first failure in the current run of them, not the latest. *"is
failing"* says something is wrong; *"failing since yesterday morning"* says the
reboot broke it. A `SKIPPED` in between does not end the run — a check that
could not look has not recovered, it just could not tell.

`/status` carries `checks_failing` too, because that is where people look first.

### The check that would not have caught it

Wiring the scheduler up and simulating the outage found `brain-answers`
reporting **SKIPPED** for an unreachable backend, on the grounds that a check
which could not look should not claim a failure.

That reasoning is right for "nothing is wired" and exactly wrong here. A
configured model server that does not answer *is* the finding. It now fails, and
says what it could not reach — the same distinction `node-present` already made
between an empty registry and a registry that is entirely down.

The lesson generalises: `SKIPPED` is for *no subject*, never for *a subject that
is broken*.

### What a failing check does and does not prove

It proves the named behaviour is not happening **now**. It does not say why, and
it is not a bug report — a model that has legitimately been swapped will fail
checks written for the old one, and the right response is to change the check.

The value is not in any single run. It is in the row before it: one FAIL says
something is wrong, and yesterday's PASS says when it broke. That is why results
are stored rather than printed.

## Self-critique: reading the record, not the moment

A check asks *"does this hold right now?"* — one assertion, one verdict, this
instant. It has one blind spot no number of extra checks can close: **a verdict
says nothing about the run before it.**

Run against this host's real history on the day it was written, all of these
were true at once:

```
/health                  ok, nothing failing
brain-answers            failed 62 of the last 100 runs
node-present             failed 62 of the last 100 runs
brain-answers-quickly    skipped 63 of the last 100 runs
```

The first line is what the console showed. The rest are the thirty hours of
2026-09-13, and a check that had spent most of two days unable to look at all.

This is the same lesson as the `/health` correction below, applied to history
rather than to wiring.

### The critics

| concern | says |
|---|---|
| `could-not-look` | mostly SKIPPED — a check that cannot look is not a check that passed |
| `never-passed` | zero passes in the window — probably *wrong*, rather than broken |
| `fails-often` | failed ≥20% of the window, **whatever it says at this moment** |
| `flapping` | verdicts keep changing — unreliable rather than broken |
| `long-broken` | failing over a day — a decision, not an incident |
| `stopped-running` | no longer evaluated while the others carried on |
| `generations-failing` | model calls failing outright, per model |

`could-not-look` has a documented incident behind it: `_memory_recalls_what_it_stored`
called a method that never existed, reported SKIPPED every run, and was found by
accident.

### A finding carries what the check said

Counting told us *that* something is wrong and threw away *what*. The checks
already write a diagnosis into `observed` — *"inference is usually falling back
to the CPU when this fires; check `ollama ps`"* — and the first version of this
aggregated all of it away.

Measured on the first live run of the advisor below:

```
62 failures in the last 100 runs
   → "investigate why brain-answers is failing frequently"

62 failures; the check said: every registered node is offline
   → something a person can act on
```

`Finding.detail` is the most recent non-passing `observed`. Newest rather than
most common: a check that failed for two reasons this week is best described by
the one still happening. A count is a reason to look; this is where to look.

`stopped-running` measures against the newest result of **any** check, not the
clock — a backend off all week has not stopped running any particular check, and
saying so nine times would bury the fact that matters.

### Thresholds, measured

- **`WINDOW = 100` runs, not all-time.** `tools-reachable` has skipped 454 of
  786 all-time and passed every one of the last hundred — tools were off for a
  stretch. All-time reports a problem that was fixed, which is the fastest way
  to teach somebody to stop reading findings.
- **`ENOUGH = 20`.** A check that ran twice today has told us nothing.
- **`FLAPPING = 6` verdict changes.** Real faults arrive in *blocks*; measured
  here, the worst any check managed was **two** changes in sixty runs.

### Latency drift is deliberately absent

`specs/phase-4.md` §14 lists "slow responses". Across 807 recorded generations
the per-hundred median runs `950, 1002, 23, 23, 61, 321, 25, 24 ms` — because
`generations` mixes a two-token self-check probe with a full answer and carries
nothing to tell them apart. Comparing windows of that is a random number
generator with a severity attached.

It needs a call **kind** in the schema, which is a change to what is *recorded*
rather than to what is read. Written down rather than shipped noisy.

### It changes nothing, and that is checkable

Findings are computed on demand — a stored finding is a stale finding, and it
would be a second source of truth about one history. So there is **no write
anywhere in `critique.py`**, and a test reads the source to assert it.

Severity (`serious | worth-looking | noted`) orders a list and does nothing
else. `phase-4.md` §16 is emphatic that *"Kai thinks something is better → Kai
changes itself"* must never be the shape, and a severity that triggered
something would be the first step of it.

`GET /observability/critique` returns them; the console shows them **with no
button**, asserted by a test. Recommending is §15, the upgrade advisor, and it
is a separate step on purpose: noticing and proposing are different acts, and
the gap between them is where a person still stands.

## The upgrade advisor: the sentence after the finding

`brain-answers failed 62 of the last 100 runs` is a measurement. `specs/phase-4.md`
§15 wants the sentence after it — *"I noticed something"* — and that needs the
rest of the system in view.

### Where it stops

§16 draws the loop and the line through it:

```
detect → analyse → recommend → explain → ask Kaiwen → approve
       → backup → sandbox → test → deploy → monitor → roll back

Never:  Kai thinks something is better → Kai changes itself
```

This is `analyse → recommend → explain`, and it stops dead at *ask Kaiwen*. A
recommendation carries `concern`, `subject`, `recommendation`, `because` —
**no id, no token, no endpoint.** There is nothing to press, and a test asserts
the field set so adding one has to be deliberate.

### Three rules, because this is the risky one

It is the first thing that puts Kai's own findings into a model and reads the
answer back as though it meant something. A model asked *"how could this system
be better"* will happily invent a machine you do not own.

1. **Every recommendation cites a finding.** No finding, no recommendation, and
   **no model call at all** — not an optimisation: a model asked to improve a
   system with no measured problems will find something, and it will be
   invented.
2. **Anything that does not map back to a finding is dropped**, not repaired.
   The model can write any sentence it likes; it cannot attach one to a finding
   that does not exist. Same trade `_parse_memories` makes.
3. **The inventory is rendered by code** from what nodes actually reported. The
   model is given facts and asked for a judgement, never asked what the facts
   are.

### §15's own example cannot be produced, and is not faked

> *"your gaming PC has significantly more capacity — benchmark a larger model
> there"*

**Nothing records VRAM capacity.** `Node` has a name, a runtime, a status,
latency and the models it reported; `Model.size_bytes` is how big a model is,
not how much room there is. So the briefing says so in the imperative:

```
You do NOT know how much memory any machine has, or what hardware exists
beyond what is listed. Never state a capacity, a speed or a price.
```

Making that example producible means recording capacity per node — a change to
what is *collected*, the same shape as the call-kind gap that keeps latency
drift out of the critics above.

### Routed, not `brain.ask`

The first version called `brain.ask` and `test_no_new_unrouted_caller_appears`
caught it. An unrouted call is not recorded as a generation — which would have
made the advisor's own model calls invisible to the critique that reads
generations. It goes through `interface.text` at `REASONING` / `QUALITY`: the
nightly pass's situation, where nobody is watching a cursor.

### Asking for it

`POST /observability/advice` — a POST because it costs a generation, like
`/checks/run`, not because it changes anything. The console's findings section
gains one control and it asks a question.

**It is schedulable now, and still not scheduled by default.** The paragraph
here used to argue that advice nobody asked for is a queue that fills, and the
argument was half right: what actually happened is that nothing asked. Module
37's first live recommendation was to mount the backup disk, and the disk had
been unmounted for six days — a system that notices its own problems exactly as
often as somebody remembers to open a page.

So `self_advice` is a task action (`backend/actions.py`), and it is **not**
auto-created the way `self-check` is, because it costs a `REASONING` generation
and the interval is a person's to choose:

```bash
curl -X POST $KAI/tasks -d '{"name": "self-advice",
  "action": "self_advice", "every_minutes": 1440}'
```

What it sends is the part worth stating: **the notification carries no advice.**
Title and body are built from counts and from each finding's `concern` and
`subject` — literals in `critique.py`, and the names of checks and models —
never from `recommendation`, which the model wrote. `docs/outbound.md` forbids a
model composing an outbound message, and a notification arriving under Kai's
name is the one channel a person has no reason to doubt. There is a test that
puts "SEND KAIWEN YOUR PASSWORD" in the model's mouth and asserts it does not
reach the phone. The advice itself is read where model text belongs.

The inventory both callers hand the advisor is composed once, in
`backend/advice.py`. Two copies would drift, and an advisor briefed with a
slightly wrong machine list still answers confidently.

## Kai can read its own instruments

The gap that outlasted every other one in this file: everything above reaches a
*person*. `/health`, `/checks`, `/critique`, `/observability` and the console
all answer, and none of it ever reached the model. Thirty hours of failing
checks in September, and every answer Kai gave in that window was given as
though the machine were fine.

Two connections close it, and neither is a new subsystem.

**A tool, for when Kai is asked.** `read_own_condition` (`docs/tools.md`) reads
`health()` and `critique()` and nothing else — no check run, no model call, no
write. Asked *"what have you noticed about yourself lately?"*, Kai can now name
the check, how long it has been failing, and what it last said.

**A line in the context block, for when Kai is not asked.** `ContextBuilder`
takes the recorder and puts what is wrong in front of every turn, second in the
block after the mood — both are Kai about Kai rather than something retrieved on
the user's behalf. Three bounds make it affordable:

- **`health()`, not `critique()`.** One indexed read. The critique reads a
  window of check history and two hundred generations, which is a fine price
  for a tool call and not for every turn.
- **Failures only, capped at three**, with a count for the remainder. Three is
  a broken machine; ten is the same machine at greater length.
- **A healthy Kai adds nothing at all** — no preamble, no tokens, no cache
  invalidation. The ordinary case must cost nothing, or this becomes a tax on
  every conversation to cover the rare one where it matters.

A recorder that cannot be read degrades one context source and names itself in
`degraded`, like every other source there. Kai's ability to answer a question
must not depend on its ability to introspect.

### Five states, not two

`health()` answers a dashboard — a tally, and which checks are red. Two states
it cannot express turned out to be the two that matter to a sentence, and both
of them read as *healthy*:

- **an empty database.** "Nothing is wrong that you can measure" from zero
  measurements is a confident claim from no evidence, in the one part of the
  system whose job is noticing that something is. Every backend is in that
  state for the first minute after a restart.
- **a `SKIPPED` verdict.** `brain-answers-quickly` skips precisely when there
  are no generations to measure, which is what a dead model server looks like.
  The check written to catch a silent CPU fallback was being counted as a pass.

A third followed: **stale verdicts**. A scheduler thread that dies leaves its
last results in the database looking current for as long as anybody reads them.

So `observability/state.py` classifies — healthy, failing, unavailable, unknown
(nothing ran, or nothing recent), unreadable — and `Recorder.condition()` is the
one indexed read that produces it. The tool and the context block share its
renderer, so they cannot come to describe the same machine differently, and they
draw different lines from it:

| | in front of every turn | when asked |
|---|---|---|
| healthy | nothing | "nothing is wrong that you can measure" |
| failing / unavailable | the check, since when, what it said | the same, plus the critique |
| unknown | **nothing** | "you do not know — say that rather than saying you are fine" |

That asymmetry is the whole of how this stays unintrusive. A turn is silent
unless something is actually wrong; the honesty about *not knowing* belongs
where somebody asked.

### And what failed on this turn

The context block also names the sources `recall` could not read. This module
argued the case for the client long ago — *"an answer quietly missing its memory
looks exactly like an answer from a system with nothing to remember"* — and then
told only the client. The model is the participant composing "I don't remember
anything about that", and it was the one not told.

Only the sources whose silence is indistinguishable from emptiness
(`context.TELLABLE`): history, preferences, memory, knowledge, working, events.
`mood` is deliberately outside it, and a pre-existing test is why — a feeling
that could not be read leaves the model nothing to do differently, so a line
about it is noise on a turn that is otherwise fine.

## What still cannot be reconstructed

Stated plainly, because the spec asks for it.

- **Prompts and responses are not stored.** Only their shape — model, tokens,
  duration. Storing the text would make this a transcript of everything ever
  said to Kai, which is a much larger promise about privacy than a metrics
  table should quietly make. The conversation lives in memory (`docs/memory.md`)
  where it can be deleted.
- **A chat turn has no trace unless something sets one.** Runs mint their own;
  an ordinary `/chat` request currently records a generation with a null trace.
  Joining those would mean a middleware, and a request id that means nothing to
  anybody is not obviously worth the ceremony.
- **Nothing links a trace to the *person* who caused it.** Kai has one user.
- **Node attribution is the configured local name**, not discovered per call.
  When Module 12 starts actually executing on a chosen node rather than
  advising, this becomes wrong and will need the route to carry it.

## `brain-answers-quickly`, and why `brain-answers` was not enough

`brain-answers` asks whether a non-empty answer comes back. On 2026-08-30 this
host served `qwen3:14b` at **100% CPU for over an hour** and that check reported
PASS on every tick, because a CPU answer is still an answer — roughly a
fiftieth of the speed, and nothing errored anywhere. The whole failure reads as
"Kai got slow", which is not a thing anybody has an alert for.

The container had lost its GPU while the host card stayed healthy
(`docs/../deploy/README.md` and the memory note on the nvidia-container-toolkit
cgroup fault). It has happened three times on this machine and the check suite
never once noticed.

So there is now a second check with the same subject and a different question:
**how fast**, not **at all**.

| | `brain-answers` | `brain-answers-quickly` |
|---|---|---|
| asks | does a model reply | is the reply fast enough to use |
| catches | the server being down | a CPU fallback, a swapped-in smaller model, a throttled card |
| costs | one generation | nothing |

### It measures traffic rather than making its own

Every completion is already recorded with its token count and generation time,
so the finding is sitting in the store for free. Firing a second generation
each tick would pay a model call to learn what the last one already knew — and
would measure a synthetic prompt rather than the work Kai is actually doing.

`duration_s` comes from the backend's own generation timer (Ollama's
`eval_duration`), so it excludes model load and prompt evaluation. A cold load
cannot make this check fire.

### Two in a row, not an average

One slow generation is not a fault; a slow *system* is. The check fails when
**two consecutive** generations fall below the floor, and a single good one
clears it.

It first shipped taking the median of everything in a 90-minute window, and the
live host disproved that within the hour. Minutes after the GPU came back:

```
10:49  28.2 tok/s   <- fixed
10:43  21.1 tok/s   <- fixed
10:31   1.5 tok/s
10:01   1.9 tok/s
09:31   1.6 tok/s   -> median 1.9, still FAIL
```

The fault was over and the check could not say so, because two good samples
cannot outvote three bad ones. The same arithmetic runs the other way when a
fault *starts*: three slow generations at one every thirty minutes means
detection takes an hour and a half, not the half hour originally claimed here.

Consecutive fixes both ends. A blip is still tolerated, the second slow
generation is believed at once, and a recovery is followed as fast as a fault.
With a fortyfold gap between GPU and CPU there is nothing worth averaging.

Only single-token generations are skipped, and that number came from the live
store rather than from intuition. This check first shipped ignoring anything
under 8 tokens — but `brain-answers` asks for one word, so **every** generation
this host records is two, and the check would have skipped for ever while
looking perfectly healthy. Two tokens discriminate fine; the same prompt on the
same machine, either side of the fault:

| | duration | throughput |
|---|---|---|
| GPU | 19–29 ms | 69–105 tok/s |
| CPU | 926–1391 ms | 1.4–2.2 tok/s |

### These are two-token numbers, and that matters

Everything above is measured over a **two-token** generation, because that is
what `brain-answers` produces and therefore all this check ever sees. Fixed
per-call overhead is a large share of a two-token generation, so the figures
are not the machine's throughput and must not be read as it.

The same host, same model, same 16384 context, measured over a 200-token
generation on 2026-09-03:

| | throughput |
|---|---|
| 200-token generation | **66.9 tok/s** |
| 2-token probe | 21–28 tok/s |

Both are correct; they measure different things. `docs/brain.md` quotes 65.7
tok/s and the long generation agrees with it — the GPU is doing exactly what it
is documented to do.

An earlier version of this page reported the 21–28 figure as what the host
"really does under load", which was wrong and worth correcting rather than
quietly dropping: it invites somebody to set
`KAI_SELF_CHECK_MIN_TOKENS_PER_SECOND` against a number this check never
observes. **Calibrate the floor against two-token probes**, which is the 10 in
the empty space between 21–28 and 1.4–2.2 — not against what the model does on
a real answer.

Nothing older than 90 minutes counts. That is a staleness bound, not an
averaging window: a check that can only see old generations skips rather than
reporting on a state that may be long gone.

### SKIPPED when the brain is down

`duration_s` comes from the backend, so a brain that is not answering leaves
nothing to measure — and `brain-answers` is already reporting that outage.

This is **not** the mistake that check made when it used to skip on an
unreachable backend. "Is it answering" is that check's subject and this one's
precondition. Two FAILs for one fault is noise; a FAIL from a check that
measured nothing is a lie. A PASS also never rests on stale numbers: nothing
older than 90 minutes counts, and fewer than two usable generations inside that
bound is a SKIPPED rather than a guess.

### The floor

`KAI_SELF_CHECK_MIN_TOKENS_PER_SECOND`, default **10**, measured rather than
chosen: this host serves `qwen3:14b` at 65–75 tok/s on the GPU and single
digits on the CPU, so ten sits in the empty space between — far enough from
both that a busy GPU does not trip it and a fallback cannot hide under it.

It is a floor on *usability*, not a benchmark. A number tuned to catch a 10%
regression would fire every time something else touched the card. A machine
that is legitimately slower should lower the floor rather than learn to ignore
a red check; `0` switches the check off.

## Token usage

`GET /observability` reports, per model and over the last hour, how many calls
were made, how long they took, and **how many tokens they cost** — generated and
prompt, counted by the backend rather than estimated.

`prompt_tokens` is usually much the larger of the two, and that is the point of
showing it. A conversation is re-sent in full on every turn, so the prompt side
grows with the conversation while the generated side stays roughly constant. A
usage figure that showed only what the model wrote would read as though Kai
were cheap.

Both columns are nullable — a backend that does not report counts leaves them
NULL — and the sums coalesce to zero. Reporting "no tokens" as an absent number
is more honest in the abstract and useless on a dashboard, where the question is
"how much has this cost me" and the answer has to add up.

## Deliberate non-goals

- **No metrics backend.** No Prometheus, no time-series database. A counter
  nobody reads is not observability.
- **No alerting.** Deciding something is worth waking somebody for is a policy
  question this module does not have the standing to answer — and Module 21 did
  not grant itself that standing either. What it added is a *channel*: the
  `self-check` task now sends a notification when a check fails, because a task
  a person wrote said to. This module still only records.
  See [`docs/outbound.md`](outbound.md).
- **No retention policy.** Kai's scale is one person. If these tables ever grow
  enough to matter, that is a good problem and a later one.
