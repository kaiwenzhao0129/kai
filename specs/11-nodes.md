# Module 11 — Distributed Runtime

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Module 1. The network between the machines must
be inspected and written down first — it is, in
[`docs/network.md`](../docs/network.md).

---

You are teaching Kai that Kai is not tied to one computer.

Different machines are nodes capable of different jobs. Kai should know which
exist, what each can do, and — the part that matters — which are actually there
right now.

```
              KAI
                │
        Node Registry
                │
    ┌───────────┴───────────┐
  VENUS                 GAMING PC
  RTX 3080 12 GB        RX 9070 XT
  Ollama                LM Studio
  always on             another site, relayed, currently serving nothing
```

## The measured reality this must model

`docs/network.md` establishes that the second node is not a peer of the first:
it sits behind a different public IP, the runtime reaches it only through a
Tailscale DERP relay at ~90 ms, and nothing is listening on it. That is not a
temporary annoyance to be designed around — it is the normal case, and the
module should make it boring.

> **Superseded 2026-09-14.** The gaming PC was moved into the same house and is
> now on this LAN at `192.168.0.136`, 0.35 ms away with no relay in the path.
> That evening Ollama was installed on it, and it became the first second node
> this registry has ever reported `online`. The module needed no change to
> handle either state, which is the claim it was making. Current measurements:
> `docs/network.md`.
>
> **One thing did need adding**: the probe now also asks `GET /api/ps`, because
> `Model.loaded` had been declared since this module was written and only LM
> Studio ever filled it in. Two nodes serving the same model made the field
> load-bearing — see `specs/12-router.md`.

## Requirements

- Register a node: name, address, runtime, what it is for.
- Report capabilities, discovered from the node rather than declared by hand.
- Probe health, with a timeout short enough that a dead node cannot stall a
  caller.
- Track online / offline / degraded, and when it was last seen.
- Report models actually available on each node, not models someone believes are
  there.
- Choose a node for a job, preferring the one that is present and close.
- Survive every node but one being unreachable.

## The behaviour that defines success

```
Gaming PC OFFLINE
        ↓
Kai continues operating
        ↓
Venus becomes fallback
```

A registry that returns a node which then fails is worse than no registry. If
`best_for` names a node, calling it must be a reasonable bet.

## Deliberate non-goals

- **No execution.** This module never sends a prompt anywhere. Knowing a node
  can do a job is not the same as giving it one; that is Module 12, and keeping
  them apart is what stops "which node" and "which model" becoming one tangle.
- **No auto-discovery.** Nodes are configured. A registry that adds whatever
  answers on a network is a security decision disguised as a convenience.
- **No credentials.** Every node is reached over the tailnet, which is the
  authentication.

## After completion

- State what the registry can promise about a node and what it cannot.
- Say what would have to change for the gaming PC to be worth routing to.
