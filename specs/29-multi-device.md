# Module 29 — Multi-Device Kai

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 11, 12 and 22, all built. It needs a
registry that knows what machines exist, a router that chooses among them, and
something that consults the router on a real request. All three exist; what is
missing is one word.

---

## The inspection this was gated on has been done

`CLAUDE.md` carries a standing gate:

> *"**Do not implement remote model execution** until the real network/API
> architecture between these machines has been inspected and written down. It
> has not been."*

**It has been.** `docs/network.md` is that inspection, measured 2026-08-25, and
its opening line answers the question the gate was protecting:

> *"the gaming PC is not on the same network as the runtime, and the runtime
> cannot reach it directly."*

Different public addresses — `76.170.7.174` and `68.109.94.27` — mean different
premises. Every byte between them goes through Tailscale's Los Angeles relay at
**86–95 ms**, and `tailscale status` today reports the machine **offline, last
seen 1d ago**. Correcting the gate is part of this module. A brief that says an
inspection has not happened, when the document is committed next to it, sends
the next session to do it again.

The gate lifting does not mean the answer changed. It means the answer is
written down: **the second machine is across the internet, usually asleep, and
90 ms is the floor before a single token is generated.**

> **Superseded 2026-09-14.** The second machine is not across the internet any
> more: it moved into this house, shares the public address `68.109.94.27`, and
> answers in 0.35 ms on the LAN. The 90 ms floor this module reasoned from is
> gone. What is left of the reason to keep remote work opt-in is not distance but
> that both machines now serve the same model, so the nearer one wins every
> tie. Ollama answers over there as of that evening (`tailscaled` is still
> stopped; Kai uses the LAN address). `Priority.QUALITY` is unchanged and still
> the only path off this machine. Re-measured in `docs/network.md`.

## Kai already decides where computation happens

`phase-3.md` says this module inherits Modules 11 and 12 rather than
rediscovering them, and that is the whole of the good news:

- Module 11 keeps a registry of machines and probes them, so *present* is a
  measured fact rather than a config claim.
- Module 12 picks a `(node, model)` pair by capability first and distance
  second, refusing to guess when nothing fits.
- Module 22 put that on the path from a message to an answer.

None of that needs building.

## The one word that is missing

`Priority.QUALITY` exists, is documented, and is unreachable.

Module 12 defines it precisely:

> *"Nobody is waiting. The most suitable model wins and distance is only a
> tiebreak. **This is the flag that lets work leave the local machine.**"*

And `backend/routing.py` hardcodes the other one:

```text
priority=Priority.LATENCY,      # in classify(), on every request
```


The only caller that ever passes a priority is `POST /route` — the endpoint that
exists to ask the router what it would do. So **work cannot leave this machine,
by construction.** Not because the second machine is offline, and not because
the relay is slow: because nothing has ever asked for the flag that permits it.

This is the same defect Module 22 was written for, one level down. A mechanism
built, tested, documented, and wired to nothing.

## What this module builds

**A way for a caller to say that nobody is waiting.**

1. `Question` carries a priority, defaulting to `LATENCY` — because most callers
   do have somebody waiting, and the default must be the safe one.
2. The callers that genuinely have nobody waiting say so: the nightly diary
   pass and the distillation that runs with it, at 03:30, against conversations
   that settled hours ago.
3. A chat request may say so explicitly. Somebody who does not mind waiting is
   the one person who actually knows that, and it is a fact about them rather
   than about their sentence.

### Why the caller and not the prompt

Module 12 refuses to infer this, and Module 22 kept the refusal: *"`QUALITY` is
what lets work leave this machine, and it is not a thing to decide on a user's
behalf from the text of their question."* That still holds. What changes is that
the *caller* may state it — and a nightly pass at three in the morning knows
something about who is waiting that no amount of reading the prompt would
reveal.

This is the same principle as Module 24's: **a caller states what kind of work
it is, and never which model.** Priority is the second half of "what kind".

### What it does not change

Nothing about the router, the registry, the relay, or which machine anything
runs on today. With no remote node configured — `KAI_NODES` is unset on this
host — `QUALITY` and `LATENCY` choose the same local model, and the only visible
difference is that one of them *could* choose otherwise if a machine were there.

That is the honest description of this module: it does not make Kai multi-device,
it makes Kai *able* to be, and it removes the reason that was never a reason.

## Requirements

- `Question` carries `priority`, defaulting to `Priority.LATENCY`.
- `classify()` accepts one and defaults to `LATENCY`, so every existing caller
  is unchanged.
- `Interface.text` accepts one, so an internal caller can state it.
- The nightly diary writer and the nightly distiller ask for `QUALITY`.
- `ChatRequest` gains an optional `priority`; absent means `LATENCY`.
- The reply already says which model answered and why — `Route.reason` names the
  node — so a request that went elsewhere is visible without new fields.
- `CLAUDE.md`'s gate is corrected to point at the inspection that satisfies it,
  and to state what the inspection found.

## Non-goals

- **No change to the router or the registry.** Both work.
- **No new transport, no attempt to reach the gaming PC directly.**
  `docs/network.md` measured why that is not available, and nothing in software
  makes two premises into one LAN.
- **No automatic promotion to `QUALITY`.** Inferring "nobody is waiting" from a
  prompt is exactly what Module 12 refuses.
- **No configuration of a remote node.** That is a deployment choice, and
  `docs/network.md` explains what it would cost.

## Tests

- A chat request defaults to `LATENCY`, unchanged from today.
- A chat request that asks for `QUALITY` produces a task with it.
- The nightly writer and distiller ask for `QUALITY`.
- Given a local model and a better remote one, `LATENCY` stays local and
  `QUALITY` leaves — the property that was unreachable before this module.
- With no remote node configured, both choose the same local model.
