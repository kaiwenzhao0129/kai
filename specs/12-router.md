# Module 12 — Intelligent Model Router

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 1 and 11. The registry must exist,
because a router with nothing to route to is a lookup table.

---

Module 1 gave Kai a model-independent brain interface. This makes it
*intelligent about which brain to use*.

Instead of every request going to one model:

```
"explain quantum physics"  →  a general model
"fix my Python"            →  a coding model
"is this spam?"            →  something small and fast
"what am I looking at?"    →  something that can see
```

## The rule the measurements give you

`docs/network.md` measured the second machine at 86-95 ms through a Tailscale
relay, against 1-17 ms for the local one. So the router does **not** get to
treat them as peers, and the ordering falls out of that without any magic
threshold:

**Prefer the closest node that can actually do the job. Go further only when
the near one cannot.**

> **The measurement changed 2026-09-14, and this time the rule had to change
> with it.** The second machine is now 0.35 ms away on the same LAN rather than
> 86-95 ms across a relay, so "prefer the closest" stopped discriminating: both
> nodes probe within noise and the remote one won six refreshes of eight.
>
> The rule is now **present → already holding the model → near**, because a cold
> start measured 7.7 s against 2 ms of distance. Capability remains the hard
> filter above all of it. The `VRAM available` and `workload` terms that
> `specs/phase-5.md` asks for are *not* implemented: no runtime reports either,
> and a guessed number would be worse than an absent one. See `docs/router.md`
> for what that absence still costs.

That is the whole latency policy. A task that says it cares about quality more
than speed can invert it, but it has to say so.

## Do not make this an LLM

Asking a model which model to ask is a second inference before the first one,
on the latency path, to answer a question that rules answer exactly. Routing is
deterministic: same task, same registry, same route, every time — and a route
that cannot be explained is a route that cannot be debugged.

Rules first. A small classifier and performance history can come later, once
there is history to learn from.

## What a route must consider

- task kind
- model capability, as **reported by the node**, never as configured
- whether tools are needed — a tool-calling request cannot go to a model
  without them
- context length
- node availability and latency
- priority: is this interactive, or is it worth waiting for something better

## Requirements

- Choose a (node, model) pair for a task, deterministically.
- Explain the choice in a sentence a person can read.
- Offer the alternatives in order, so a caller that fails over has somewhere to
  go.
- Return nothing rather than something wrong.

## Deliberate non-goals

- **No execution.** The router names a destination; the brain talks to it.
- **No new transport.** Reaching a remote node is the adapter's job.
- **No learning.** Performance history needs history.

## After completion

- Show what it routes to today, on the real registry.
- State what it would do differently if the second node were online, and be
  honest about whether that would be an improvement.
