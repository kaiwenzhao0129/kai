# Tasks

## Phase 16: opt-in follow-ups

Follow-ups use the existing `once` task scheduler and the shared SQLite file.
They are disabled by default. On the home page, enable **Let Kai offer
follow-ups**, enter a topic and time, or type “Remind me tomorrow to check the
camera.” That exact phrasing schedules 09:00 in the browser's local time zone.
The scheduler marks the request ready at its due time; a signed-in, visible
page claims it once and shows its stored reason and opener. **Talk now** starts
a normal conversation, while **Snooze**, **Dismiss**, and **Don't bring this up
again** persist distinct outcomes. The `GET /followups` endpoint lists saved
requests and settings; `DELETE /followups/{id}` clears one. The narrow cookie
controls on this page do not grant action approval or arbitrary memory writes.

`PUT /followups/settings` accepts `enabled`, `quiet_start`, `quiet_end`
(`HH:MM` in the server's local time zone), `min_hours`, and `activity`.
The default quiet interval is 22:00–08:00 and the minimum interval between
offers is 12 hours. Set activity to `gaming`, `editing`, or `call` to suppress
offers. Device activity other than `idle`, and any conversation activity in the
last five minutes, also suppress claims. Only explicit user requests can create
follow-ups; inferred personal topics do not become proactive prompts.
The exact browser reminder phrase links its follow-up to the conversation;
correcting or forgetting a memory sourced from that conversation disables the
follow-up before it can be offered again.

Module 17. What Kai does later, and again.

Specification: [`specs/17-tasks.md`](../specs/17-tasks.md).

## Not the planner

| | planner | tasks |
|---|---|---|
| answers | what should I do | when should it happen |
| lifetime | until the goal is met | until somebody deletes it |
| repeats | no | usually |
| exists without a goal | no | yes — "back up nightly" is not a goal |

A plan is a decomposition. A task is an alarm clock attached to one.

## A task names an action, never code

`action` is a key into a registry the backend owns. Nothing evaluates a string
and nothing is handed a callable. That matters more than it looks: after Module
13 a model can, indirectly, cause a task to be written — so "a task may name
arbitrary code" would mean "a model may run arbitrary code with one level of
indirection".

```bash
curl localhost:8000/tasks/actions
# ["noop", "refresh_nodes", "run_goal", "self_check", "write_diary"]
```

An unknown action is refused **at creation**, not at first run. A task naming a
missing action would otherwise sit in the list looking scheduled and fail
silently at three in the morning.

### `run_goal` and the sentence that matters

It hands a goal to the orchestrator, so every existing gate applies. A scheduled
run that wants to write **queues the writes and stops**, exactly as an
interactive one does, and a person approves them later at `/runs`.

> **Unattended is not unsupervised.** Kai does the reading, the reasoning and
> the proposing while nobody is watching. The deciding still waits for somebody
> who is.

### `speak_up`: Kai speaking first (2026-09-29)

The one action that starts a conversation. A person writes the task, and so
chooses when - no task, no unprompted speech:

```bash
POST /tasks {"name": "evening", "action": "speak_up", "trigger": "daily",
             "daily_at": "19:30", "arguments": {"hint": "It is evening."}}
```

It says nothing when nobody has her page open (no `/device/stream`
subscriber), when anyone spoke in the last `quiet_minutes` (20), or when the
model answers `SKIP`. Otherwise it asks for one or two sentences with **only
her own state** in front of the model - the clock and place, her mood, her
recent diary, the pinned owner profile; no memory recall, no inbound events,
no tools - records the line as her turn in a new conversation ("Kai spoke
first"), and bumps the device stream's `said`. The home page fetches
`GET /device/said`, shows the line, says it if her voice is on, and adopts the
conversation so a reply continues from it. It never reaches a phone: that is
`notify`, whose words a person wrote. See `backend/speakup.py`.

Checked on a dev copy: with nobody watching, *"not said: nobody has her page
open"*; with the page open she said *"The sun's already high enough to make
shadows short - you must've been up early. How'd the morning treat you?"*, the
page showed it, a reply continued the same conversation, and the next run
declined, *"a conversation is under way"*.

## Schedules

```bash
curl -X POST localhost:8000/tasks -d '{"name":"nightly-backup","action":"run_goal",
  "trigger":"daily","daily_at":"03:00","arguments":{"goal":"back up Kai and verify it"}}'

curl -X POST localhost:8000/tasks -d '{"name":"watch-nodes","action":"refresh_nodes",
  "trigger":"every","every_minutes":15}'

curl -X POST localhost:8000/tasks -d '{"name":"on-gaming-pc","action":"run_goal",
  "trigger":"on_event","event":"node-online","arguments":{"goal":"benchmark the new node"}}'
```

| trigger | when |
|---|---|
| `once` | at one moment, then it disables itself |
| `every` | on an interval, minimum one minute |
| `daily` | at a local time of day |
| `on_event` | when something named happens; no clock at all |

**Local, not UTC.** "Back up at 3am" means 3am where the machine is, and
following the clock through a daylight-saving change is what a person expects.

**No cron syntax** — five positional fields nobody can read without a reference
page, to express schedules you will write twice.

An `every` interval is measured **from the scheduled time**, not from when the
last run finished. Measuring from completion turns a ten-minute schedule into a
fourteen-minute one as soon as the job takes four minutes.

### Catching up, once

The hard case is a machine that was off. Closed on Friday, opened on Monday, an
hourly task missed seventy-two occurrences.

Kai runs it **once**. The occurrences in between are gone, deliberately —
running seventy-two times is never what anybody wanted; it is a thundering herd
caused by a laptop lid.

A task that genuinely must account for every interval should look at what it
last processed rather than trusting how often it was called. That is what the
diary already does with `catch_up`.

## Failure and retry

Three attempts by default, backing off 30s, 60s, 120s. Then the task is marked
`failing` — and **keeps its schedule**. A nightly backup that failed tonight
should try again tomorrow rather than stay broken until somebody notices. A
successful run clears the state.

The retry counter is derived from recorded attempts rather than held in memory,
so a restart mid-backoff does not hand out a fresh budget. `last_run` is the
boundary between occurrences, and **getting that wrong is not cosmetic**: an
earlier version counted every failure ever recorded, which left a task that
exhausted its retries once permanently at attempt four — it would give up
instantly on every future occurrence, having never retried again. Found by
running it; there is a test named after the property.

## What the stop switch does

If Kai is stopped, no task runs. Three things follow, and the third is the one
worth reading twice:

1. A tick does nothing at all — no work, no records.
2. `POST /tasks/{id}/run` is refused too, and records the refusal. The scheduler
   checks in `run` itself rather than trusting its caller: a halt that one entry
   point can walk around is not a halt.
3. **`next_due` does not move.** A stopped Kai that kept advancing schedules
   would silently skip every occurrence of every task for as long as it was
   halted. Quietly losing work is a worse failure than obviously not doing it.

So a task due during a stop waits, and runs **once** on resume — not once for
each occurrence it slept through. A refusal never spends a retry either; being
blocked is not the task failing.

## Cancellation, stated honestly

`POST /tasks/{id}/disable` stops **future** runs. It does not stop a run already
in flight — Python cannot kill a thread ([`governance.md`](governance.md)), and
the governor's wall clock is what bounds what is currently executing. Saying
otherwise would be a comfortable lie about a switch somebody reaches for when
they are worried.

To stop something happening *right now*, use the emergency stop. To stop it
happening *again*, disable the task.

## Every run is traced

```bash
curl localhost:8000/tasks/3/attempts
```

Each attempt carries a `trace`. Hand it to
`/observability/traces/{trace}` and you get every generation and every tool call
that task made — which is why Module 17 came after Module 20 rather than before.

## Limits

| | |
|---|---|
| tick interval | 30 s |
| minimum `every` interval | 1 minute |
| concurrency | **one task at a time** |
| default retries | 3, backing off from 30 s |

**Sequential on purpose.** Kai's realistic task count is single digits, and a
pool buys parallelism nobody needs in exchange for two tasks racing on the same
file with no way to reason about it. The cost is real and stated: a long task
delays the next one. A task still running when its next occurrence falls due is
skipped rather than overlapped — the alternative is how a backup corrupts what
it is backing up.

The tick interval is not schedule precision; it is the granularity of lateness.
At 30 s it sits well below the one-minute floor a schedule may specify, so no
schedule can be missed by rounding.

## Turning the worker off

```bash
KAI_TASKS_ENABLED=false
```

The API still serves `/tasks` — you can create, read and disable them, and
`POST /tasks/{id}/run` still works. Nothing fires on its own.

Two reasons it exists. A second backend serving the API must not race the first
to run the same task; one machine owns the clock. And a process that should not
share itself with a background worker — a test suite, most obviously — should be
able to say so. A scheduler thread firing whatever happens to be due races with
whatever the caller is asserting, and the failure surfaces somewhere else
entirely.

`Scheduler.shutdown()` waits for a tick already in flight, bounded at five
seconds. Setting the flag and returning left a thread querying stores the caller
was about to close, which showed up as `sqlite3.ProgrammingError: Cannot operate
on a closed database` from a daemon thread during shutdown — attributed, of
course, to an unrelated test.

## Not done here

- **No distributed scheduling.** One machine owns the clock.
- **No alerting on failure — resolved in Module 21.** A `failing` task is
  visible at `GET /tasks` and in the dashboard, and this module still tells you
  nothing about it. What changed is that there is now somewhere to say it: a
  task can name the `notify` action, and the policy question stays answered by
  the person who wrote that task rather than by any module.
  See [`docs/outbound.md`](outbound.md).
- **`nightly.py` still runs its own thread**, now for two jobs: memory
  distillation and then the diary. The `write_diary` action exists, so the diary
  *could* become an ordinary task, but migrating a working nightly job to prove
  a point is how a working nightly job stops working.
