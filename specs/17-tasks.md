# Module 17 — Automation & Task Engine

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 13, 19 and 20. Scheduling work nobody
watches requires a way to stop it and a way to find out afterwards what it did;
without both, this module is how Kai gets into trouble unobserved.

---

Kai can do things later.

This is **not** the planner. The planner answers *what should I do*; this
answers *when, and what happens if it fails*.

## What already exists

`backend/nightly.py` runs the diary once a day on a daemon thread. It proves the
always-on service can carry a schedule, and it is one hardcoded job — the shape
is right, the generality is missing. Its two good decisions should survive into
this module:

- **Sleep to a wall-clock time, not on an interval.** A host that suspends for
  six hours wakes up and does what it owes, rather than drifting six hours
  further behind every time it happens.
- **Nothing in the loop may take the backend down.** Catch everything, log it,
  try again next time.

## What a task may do

A task names an **action from a registry** and supplies arguments. It does not
carry code. A task that could name arbitrary code is a configuration file with
`exec()` in it, and it would be reachable by anything that can write a task.

One built-in action hands a goal to the orchestrator. That is the interesting
one, and the constraint it inherits is the point:

> A scheduled run that wants to write **stops and waits for a human**, exactly
> as an interactive one does. Unattended is not unsupervised.

## Requirements

- Schedules: once at a time, every interval, daily at a local time, and on a
  named event.
- Tasks persist, survive a restart, and record every attempt.
- Retries with backoff, bounded, and a failure that stops retrying rather than
  retrying forever.
- Enable, disable and delete a task.
- A missed occurrence is caught up **once**, not once per occurrence missed.
  A laptop closed for a week must not wake up and run a hundred and sixty-eight
  hourly jobs.
- **The emergency stop halts the scheduler.** A stop that leaves scheduled work
  running is not a stop.
- Every execution is traced, so `docs/observability.md` can answer what it did.

## Example, from the brief

```
When gaming PC becomes online
   → register node
   → benchmark availability
   → update routing table
```

Note what `docs/network.md` established: that machine is at another site behind
a relay and is usually offline. An event-triggered task whose event fires rarely
and unpredictably is the normal case, not the exotic one.

> **Superseded 2026-09-14.** It is no longer at another site, and no longer
> offline: it is on this LAN serving models over Ollama. The example above —
> *when gaming PC becomes online → register node* — stopped being hypothetical
> that evening, though it was a person who did it rather than a task.

## Deliberate non-goals

- **No cron syntax.** Five positional fields nobody can read without a reference
  page, to express schedules a person will write twice.
- **No distributed scheduling.** One machine owns the clock.
- **No killing a running task.** Python cannot kill a thread
  (`docs/governance.md`); disabling prevents the next run and the governor's
  wall clock bounds the current one. Say so rather than implying otherwise.

## After completion

- State what happens to a task that is due while Kai is stopped.
- Say what cancellation does and does not do to work already in flight.
