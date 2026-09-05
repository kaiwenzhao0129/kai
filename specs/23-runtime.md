# Module 23 — Kai Core Runtime

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Module 22, which is built. It needs no new
infrastructure. What it needs is that composition has stopped moving: Module 22
added the last thing that had to be threaded through startup, and a module that
rewrites the lifespan should be written after the last module that extends it,
not before.

---

## The problem this module exists for

[`phase-3.md`](phase-3.md) asks for "one runtime that runs them" instead of
twenty modules that can work. The temptation is to read that as an invitation to
build a framework — a service manager, an event bus, a supervisor tree — and
then to have built one.

So this module starts where Module 22 did, by naming what is actually broken.
Three things are, all of them verified by running the code rather than by
reading it, and all three are properties of `create_app`'s 192-line `lifespan`.

### A failed startup leaves every store it already opened, open

The teardown lives after `yield`. If any module raises while being built, the
`yield` is never reached, the lines after it never run, and everything
constructed up to that point stays open — file handles, SQLite connections, and
whatever a later module would have needed to close.

Confirmed: make `Knowledge.from_config` raise, start the app, and
`app.state.memory` is still a live, queryable store after the failure.

This is the ordinary case, not an exotic one. A full disk, a corrupt database, a
bad path in `.env` — the same `.env` that this repository has already had one
data-loss trap in — all arrive as an exception partway down a list of twenty
constructors.

### One failing `close()` abandons every store after it

Teardown is a straight-line sequence of ten `close()` calls with nothing around
them. `memory` is first and `diary` is last.

Confirmed: make `memory.close()` raise, and the other nine are never called. The
exception escapes `lifespan` entirely.

The asymmetry is what makes this worth fixing rather than tidying. A store that
fails to close is *already* the situation where the remaining nine most need
closing, and it is the exact moment the code stops trying.

### `/health` cannot report that anything is wrong

```python
class HealthResponse(BaseModel):
    status: Literal["ok"]
```

The type admits one value. `health()` returns that literal without consulting
anything, so a supervisor polling `/health` learns that the process is answering
HTTP — which the HTTP response already told it — and nothing else.

Kai has a scheduler thread, a nightly diary thread, ten stores and a model
backend. None of their states reaches this endpoint. `/status` does reach the
model, deliberately and expensively, which is why it is not what a supervisor
should poll every ten seconds.

This is the same defect as Module 22's orphaned router, in a different place: a
green light wired to nothing is worse than no light, because it is believed.

### And one thing that is *not* broken, stated so nobody fixes it

Ownership — *"the caller injected this, so the caller closes it"* — is written
twice, about a hundred lines apart: eleven `X if X is not None else build()`
sites and ten `if X is None: close()` sites. Every one of the ten closeable
modules is closed, and the two lists agree. **Checked, and correct today.**

So this is fragility rather than a bug: an invariant held by vigilance across a
hundred lines, where adding a module means remembering a second place. Worth
removing as a consequence of fixing the three real defects, not worth a module
of its own.

## What this module builds

**A runtime object that owns lifecycle, and nothing else.**

Not a framework. The runtime knows how to build things in order, tear them down
in reverse, and say what state they are in. It does not know what any of them
are for, does not route messages between them, and does not restart them.

The shape, stated so the implementation does not get to invent it:

1. Something registers each component with the runtime under a name, together
   with how to close it — **and ownership is recorded at that one point**, so an
   injected component is registered without a teardown rather than remembered as
   an exception a hundred lines later.
2. Building is ordered and reversible. **A failure partway tears down what was
   already built**, in reverse order, before the error propagates. A startup that
   fails must leave nothing open.
3. Stopping runs every teardown **even when one raises**, in reverse order,
   collecting failures and logging them. The first exception must not cancel the
   other nine.
4. The runtime can report the state of what it holds, and `/health` reports it.

Point 3 has a rule that is easy to get backwards: teardown collects errors and
keeps going, but it does not swallow them. A shutdown where three stores failed
to close and nothing said so is how a corrupt database gets discovered a week
later by somebody else.

## The event bus, decided rather than deferred

`docs/architecture.md` lists *"no plugin system, no dependency-injection
container, no event bus"* among its deliberate non-choices, with the standard
that function arguments are enough **until something proves otherwise**. Module
22 deferred the question here on purpose, so this module has to answer it.

**The answer is still no, and the reason is that nothing has proved otherwise.**

Kai already has three publish-subscribe relationships, and all three are a
function argument: the brain takes an `observer` and never learns it is a
recorder; the registry takes a `prober`; memory takes an `embedder`. They work,
they are typed, and each one is traceable by reading a call site. An event bus
would replace three legible arguments with one indirection that a reader has to
search for, and it would do it in the module whose job is to make failure
*more* observable.

What would prove otherwise, written down so the next person has a test rather
than an argument: **a producer that must not know its consumers, and more than
one consumer that can appear at runtime.** A skill wanting to react to something
the core does would qualify — the core cannot import a skill, and skills arrive
after startup. That does not exist yet. When it does, Module 16 is where the
requirement will come from, and this decision should be reopened then.

## Requirements

- A runtime that registers components by name, with ownership decided at the
  point of registration and nowhere else.
- Startup that tears down what it built if a later component fails, in reverse
  order, before re-raising the original error. The original error, not one from
  the cleanup.
- Shutdown that attempts every teardown, in reverse order, even when one raises;
  logs each failure with the component's name; and reports that failures
  occurred rather than swallowing them.
- Background workers - the scheduler and the nightly diary thread - registered as
  components like everything else, so stopping them is not a special case ahead
  of a sequence that has its own rules.
- `/health` able to say something other than `ok`, naming which components are
  not, and still not contacting the model. It stays cheap enough to poll.
- `create_app` keeps every injectable parameter it has, and every existing
  `app.state` attribute keeps its name. This module changes how things are held,
  not what holds them.

## Non-goals

- **No event bus.** Decided above, with the condition that would reopen it.
- **No restarting or supervision.** A runtime that restarts a failed component is
  a runtime that can mask a failure it should be reporting, and the thing that
  restarts Kai is systemd, which already does it properly. Report state; let the
  supervisor act.
- **No process management, no service discovery, no multi-process anything.**
  Module 29 is where machines other than this one become real.
- **No change to what any module does.** If a store's behaviour changes, this
  module has gone wrong.
- No new dependency.

## Tests

- A component failing to build tears down the components built before it, and
  the error that propagates is the original one.
- A teardown that raises does not prevent the remaining teardowns from running.
- Teardown failures are reported, not swallowed.
- Components are torn down in reverse order of construction.
- An injected component is never closed by the runtime; a built one always is.
- `/health` reports `ok` for a healthy runtime and something else when a
  component is not, and contacts no model on either path.
- Every existing `app.state` attribute still exists, and the full suite that
  predates this module still passes unchanged.
