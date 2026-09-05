# Module 22 — System Integration

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 11, 12, 13 and 16 being built, which
they are. It needs no new infrastructure — every machine, model and disk this
module touches is already inspected and written down. It is the first module
whose gate is not about hardware at all: what it needs is that the subsystems it
connects have stopped changing shape, and after Module 21 they have.

---

## The problem this module exists for

[`phase-3.md`](phase-3.md) states the change of question: the subsystems are
built, and the question becomes whether they add up to something a person uses.
This module is the first answer, and it starts by naming what is *not*
connected rather than by drawing a diagram of what is.

`create_app()` builds twenty-two modules and hands them to routes. That is real
integration and it works. But the chain Phase 3 describes —

```
User -> Interface -> Brain -> Router -> Orchestrator -> Memory/Knowledge
     -> Skills/Tools -> Execution -> Observation -> Evaluation
```

— has two links that are wired only on the diagram. (This spec first said
three. The third turned out to be already connected; it is kept below, corrected,
because a spec that quietly drops a claim teaches nobody why it was wrong.)

### The router is orphaned

Module 12 decides which model, on which machine, should answer a request. It is
tested, documented, and consulted by exactly one thing: the endpoint that exists
to ask it. Nothing on the path from a user's message to an answer calls it.

`routes/chat.py` is candid about this in its own docstring — *"no prompt
construction, no model selection and no conversation state here"* — and it is
right that chat should not select a model. The problem is that nothing else does
either. Every request is answered by whatever single model `Config.brain` named
at startup, and the router's careful ordering of nodes by measured latency
decides nothing.

So Kai has a model router that cannot route. That is not a missing feature; it
is a subsystem that silently does nothing, which is worse, because the
dashboard shows it green.

### The brain cannot be told where to go

The reason the router is orphaned is not an oversight in chat. It is that
`Brain` binds an adapter — a provider and a model — at construction, and every
call goes to that one. `Route` names a `(node, model)` pair. There is currently
no way to hand that pair to a brain and have the call land there.

This is the architectural decision this module exists to make, and it must be
made deliberately, because the obvious fix is the wrong one:

**Do not let the router reach into the brain, and do not let the brain import
the router.** `docs/architecture.md` states the rule — *"`router` importing
`brain` would be the same bug in a new place. It decides which model should
answer and must not be able to ask one"* — and the inverse is equally true. A
brain that consults a router has learned that more than one model exists, which
is precisely the knowledge Module 1 was built not to have.

The composition therefore belongs where every other composition in this codebase
already lives: the backend. `backend/context.py` reads four modules at once
because composition lives where composition lives; `backend/orchestrator.py`
holds all four of brain, tools, planner and runs because it is the only thing
that may. Model selection is the same shape and gets the same treatment.

### Skills are already in the loop - corrected 2026-09-05

This spec originally claimed a third disconnection: that Module 16 was built and
`backend/agent.py` had never heard of it. **That was wrong, and checking it
before building anything is why it is written down rather than fixed.**

`app.py` has assembled the tool manager from `*app.state.skills.tools()` since
Module 16 landed on 2026-08-27, so a skill's tools go into the same registry as
the built-ins and reach the loop through `tool_schemas()`. Verified by running
it: a loaded skill's tool appears in the schemas offered and executes in
`agent.run`.

`agent.py` not mentioning skills is the design working, not a gap. It is the
same arrangement this spec insists on for models a paragraph below - the loop
does not know where a capability came from, exactly as a brain does not know
that models are plural.

What was genuinely missing is a *test*. The property held by construction and by
nobody's assertion, which is the state in which a refactor removes something and
the suite stays green. So this module adds the assertions rather than the wiring:
a skill's tool is reachable from the loop, and a skill's *write* stops the loop
or is collected as a token, never executed on the model's say-so.

Skill *actions* reach the task engine through `ActionRegistry` on the same line
of `app.py`, and are similarly already connected.

## What this module builds

**One composition point that turns a request into a routed brain call**, in the
backend, and nowhere else.

The shape, stated so the implementation does not get to invent it:

1. The backend classifies the incoming work as a `Task` — Module 12's own
   vocabulary, `TaskKind` and `Priority`. This is the only new judgement, and it
   is rules, not inference. Asking a model which model to ask is exactly what
   Module 12's docstring refuses.
2. It asks the `Router` for a `Route`.
3. It obtains a `Brain` addressed at that route, and calls it.
4. It records the route on the turn, so `route.reason` reaches observability
   and the user. Module 12 built `reason` for the question *"why did it use the
   small model"*; that question is asked of a chat reply, not of a routing
   endpoint, and today the answer cannot be found there.

Step 3 is the one with a real choice in it, and the spec settles it rather than
leaving it to the implementation: **brains are obtained from a keyed provider,
not mutated.** A `Brain` stays immutable and single-model — one adapter, one
model, as Module 1 has it. The backend holds something that maps a `Route` to a
brain for that route, constructing and caching one per address. A per-call
`model=` argument threaded through `ask`, `stream` and `complete` would put
model selection inside the module that must not know models are plural, and
would have to be threaded through every call site forever.

**When the router returns `None`, the configured brain answers.** Module 12
returns `None` rather than guessing, and that must not become an error page.
Degrading to the default model is the honest behaviour, and it is recorded, not
silent.

## Requirements

- A brain provider in the backend, keyed by `Route.address`, that constructs at
  most one brain per `(node, model)` and caches it for the process lifetime.
- Classification from a chat request to a `Task`, by rules, in the backend.
- The chat path and the orchestrator's step execution both route. Two callers,
  one composition point — not two copies of the logic.
- `Route.reason` recorded on the turn and returned to the caller, and present in
  what observability records.
- `None` from the router falls back to the configured brain, logged at INFO with
  the reason it fell back.
- A node that is registered but unreachable must not strand a request. Failure
  to reach a routed node falls back to the configured brain the same way, and
  says so.
- Skills reachable from the agent loop, subject to every limit `agent.py`
  already enforces: a skill that writes is a write, and stops the loop or
  collects a token exactly as a tool does. A skill must not become a way around
  the permission gate. **Already true** - see above; this module asserts it
  rather than builds it.

## Non-goals

- **No event bus.** `docs/architecture.md` lists it as a deliberate non-choice,
  and Module 23 is where that decision gets revisited with the whole runtime in
  view. Introducing one here, as an implementation detail of routing, would
  settle Module 23's central question by accident. This is the exact failure
  `phase-3.md` warns about for Module 25.
- **No remote model execution beyond what `docs/network.md` supports.** The gate
  in `CLAUDE.md` still holds. This module makes routing *effective*; it does not
  make the gaming PC reachable.
- **No new autonomy.** The write policy, the confirmation tokens and the
  READ-only agent loop are untouched. Module 25 answers that, deliberately.
- No changes to `Brain`'s public interface, and no new dependency.

## Tests

- A route to a non-default model produces a call to that model, not the default.
- The router returning `None` produces an answer from the configured brain, and
  a log line saying so.
- An unreachable routed node produces an answer from the configured brain rather
  than an error.
- The brain provider constructs one brain per address and reuses it.
- `route.reason` survives to the chat response and to the recorder.
- A skill that writes stops the loop or collects a token, and never executes on
  the model's say-so alone.
