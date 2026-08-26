# Module 19 — Safety & Governance

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Module 6. Module 13 should exist first, because
an orchestrator that runs many steps unattended is what makes most of this
urgent rather than theoretical.

---

Kai can now modify files, run commands, work a plan across many steps, and be
pointed at more than one machine. This module is what has to be true before any
of that runs while nobody is watching.

## What already exists and must not be rebuilt

The permission model is **done** and stays as it is:

| level | rule |
|---|---|
| `READ` | observes only, runs freely |
| `WRITE` | changes something recoverable, requires confirmation |
| `DANGEROUS` | destructive or outward-facing, confirmation **and** an allowlist |

Confirmations are fingerprint-bound single-use tokens the manager mints itself.
The agent loop caps iterations; the orchestrator caps steps and holds writes for
batch approval. **Every write is confirmed, with no exceptions**, and this
module does not add a tier that changes that. A guarantee that takes one
sentence to state is the reason the tool system is reviewable at all:

> No text the model read can cause a write.

## What is missing

Four things, all additive:

1. **An audit log.** Kai can act and leave no durable record of having acted.
   "What did it do, when, was it allowed, did it work" currently has no answer
   after the process exits.
2. **An emergency stop.** There is no way to halt Kai except killing the
   process, which loses whatever it was in the middle of.
3. **An execution ceiling.** A tool that hangs hangs its caller forever, and
   inside an agent loop that means the whole run.
4. **Rate limits.** Nothing bounds how much can happen in a minute. A loop that
   the iteration cap does not catch can still do a great deal.

## Requirements

- Record every tool decision durably: what, when, which permission, allowed or
  refused, why, how long, and whether it worked.
- The record must survive a restart and must not be something Kai can rewrite.
- One switch that stops everything, that a human sets, that **survives a
  restart**. A stop undone by a crash is not a stop.
- A wall-clock ceiling per tool call, and an honest account of what that can and
  cannot do to code already running.
- A ceiling on calls per window, per tool and overall.
- Refusals are recorded as carefully as successes. A denied action is the most
  interesting line in an audit log.

## Deliberate non-goals

- **No new permission tier.** Decided: see above.
- **No sandboxing.** Confining a tool to a jail is an operating-system job and a
  much larger one. `allowed_paths` is the current containment and this module
  does not replace it.
- **No alerting.** Noticing something in the log and telling somebody is Module
  20's problem.

## After completion

- State exactly what the execution ceiling does *not* stop, plainly.
- Say what an auditor could and could not reconstruct from the log alone.
