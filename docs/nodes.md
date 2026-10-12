# Nodes

Module 11. Which machines Kai could use, and which are actually there.

Specification: [`specs/11-nodes.md`](../specs/11-nodes.md).
Measured network reality: [`network.md`](network.md).

## What it is for

Kai is not tied to one computer, but it is running on one, and the difference
between "a machine exists" and "a machine will answer" is the whole module.

```
              KAI
                │
        Node Registry
                │
    ┌───────────┴───────────┐
  venus                 gaming-pc
  Ollama, RTX 3080      LM Studio, RX 9070 XT
  ONLINE, 17 ms         OFFLINE — another site, nothing listening
```

That is not a hypothetical. It is what the registry reported the first time it
was pointed at the real machines.

**Superseded twice on 2026-09-14.** The gaming PC moved into the same house
(0.35 ms away on the LAN), and that evening Ollama was installed on it. The
registry now reports:

```
local      online   3 ms    qwen3:14b, qwen2.5vl:7b, moondream, embeddinggemma
gaming-pc  online   4 ms    qwen3:14b
```

Two online nodes, for the first time. Note what did *not* need changing to get
there: the module was written against a node that never answered, and the code
that handled that handles this. See [`network.md`](network.md).

## What it promises, and what it does not

**It promises** that a node answered a listing endpoint within the last probe,
in under two seconds, and reported these models.

**It does not promise** that a call will succeed. The model may be unloaded, the
machine may go down between the probe and the call, and the only honest response
to either is to notice quickly.

What it will not do is invent a node. `best_for` returns `None` when nothing can
serve the request, because a registry that names a node which then fails is
worse than no registry at all — it converts a clear failure into a confusing one
further down.

## Status, and why there are four

| status | meaning |
|---|---|
| `online` | answered promptly and is serving models |
| `degraded` | answered, but is a bad bet — too slow, or serving nothing |
| `offline` | did not answer. `error` says why |
| `unknown` | registered, never probed |

`degraded` and `offline` are kept apart because they need different responses.
An offline node might come back on its own. A node answering in 900 ms with an
empty model list is working exactly as configured and will stay that way until
somebody changes something.

`unknown` is not `offline`. Nobody has looked, and saying a machine is down
because you did not check is a lie a status page should not tell.

Going down **keeps `last_seen`**. "Down, and it was fine an hour ago" and "down,
and never once answered" are different situations, and only one of them is worth
waiting out.

## Capabilities are discovered, not declared

A model someone believes is installed and a model the node lists are different
claims, and only the second is worth routing to. So every capability comes back
from the node itself:

```
venus     online      17ms
   embeddinggemma:latest      caps=embedding
   qwen3:14b                  caps=completion,tools,thinking
```

Ollama reports this per model. LM Studio reports a coarser `type`
(`llm` / `embeddings` / `vlm`), normalised into the same vocabulary so the
registry never branches on which runtime answered. An empty capability list
means the node did not say — which is not the same as *cannot*.

**Residency is discovered the same way, as of 2026-09-14.** A second call,
`GET /api/ps`, asks which models are in VRAM *now* — `/api/tags` only says what
is installed. Separate question, separate answer, and a 7.7 s difference riding
on it, so the registry asks both and Module 12 sorts on the result. If
`/api/ps` does not answer, residency is `None` — unknown, which the router ranks
between *loaded* and *cold* rather than guessing either way.

That `qwen3:14b` advertises `tools` matters more than it looks: Module 12 cannot
send a tool-calling request to a model that does not do tools, and now it does
not have to guess.

## Configuration

The machine Kai runs on is **not configured**. It is derived from the brain
settings, so Kai knowing about itself cannot drift from the model it is actually
using. Other machines are declared:

```bash
KAI_NODE_NAME=venus
KAI_NODES=gaming-pc=ollama@http://192.168.0.136:11434
```

A node can be scoped to one job. For the current split, deploy the gaming PC as
vision-only so an installed general model there is never a chat candidate:

```bash
KAI_NODES=gaming-pc[vision-only]=ollama@http://100.114.70.81:11434
```

The router still uses that node for `TaskKind.VISION`; it excludes it from chat,
planning, and other task kinds. Keep `KAI_VISION_BASE_URL` on the same endpoint.
The generation health probe uses only an already-loaded vision model on a
scoped node; it does not reload vision after the workload gate unloads it, or
load a chat model. Live camera startup requires this explicit role too.

The earlier unscoped LAN example was the live setting on 2026-09-14.
It named the **LAN** address, because
`tailscaled` is stopped on that machine, and the **`ollama`** runtime, because
`brain.adapters.PROVIDERS` is `("ollama", "echo")` — see the gap below.

Plain text rather than JSON in an environment variable, which is a thing nobody
types correctly twice. A malformed entry **raises at startup** rather than being
skipped: a node silently dropped for a typo is a node that is mysteriously never
used, and making absence visible is the entire point.

Nodes are configured, never discovered. A registry that adds whatever answers on
a network is a security decision disguised as a convenience. Every node is
reached over the tailnet, which is the authentication.

**An in-process brain produces no node.** `echo` is a stub with no endpoint,
nothing to probe and no host — registering it would put an entry in the list
that no probe can reach and no caller can use.

## Using it

```bash
curl localhost:8000/nodes                       # last known state, no probing
curl -X POST localhost:8000/nodes/refresh       # probe them all
curl -X POST 'localhost:8000/nodes/refresh?name=venus'
curl localhost:8000/nodes/venus
```

`GET /nodes` deliberately does not probe. A status page that health-checks the
world on every render turns a dead node into a slow page.

`/status` carries the summary: `nodes` and `nodes_present`.

## Limits

| | |
|---|---|
| probe timeout | 2 s (`TIMEOUT_SECONDS`), per call |
| calls per probe | 2 for Ollama — `/api/tags` then `/api/ps` |
| degraded above | 750 ms (`DEGRADED_ABOVE_MS`) |
| probing | sequential |

The probe timeout is deliberately not `BrainConfig.timeout`, which is 120 s. That
is right for generation — a long answer takes as long as it takes, and a cold
model spends ~7 s loading before it says anything — and completely wrong for a health check. A question that takes two
minutes to answer "no" is useless to a caller deciding where to send work.

750 ms is not trying to exclude the gaming PC on latency; it passed at 86–95 ms
across the old relay path and passes by a wider margin now that it is 0.35 ms
away on the LAN. It is there to catch a node that is swapping, thermally
throttled, or busy doing something else.

Probing is sequential because the realistic node count is two. The worst case
was four seconds and is now eight, since a residency check on 2026-09-14 added a
second call per Ollama node — still a thread pool guarding nothing, and still
far from the 30-minute refresh interval. If the count ever reaches a dozen,
`Registry.refresh` is the line to change.

`latency_ms` is timed on the listing call alone, deliberately: the number keeps
meaning what it meant before residency was asked about, so `DEGRADED_ABOVE_MS`
did not silently change threshold.

## What made the gaming PC worth routing to

Both requirements were met on 2026-09-14, in one evening, after a month of
neither:

1. ~~**A direct path.**~~ Same LAN, `192.168.0.136`, 0.35 ms, no relay.
2. ~~**Something listening.**~~ Ollama 0.34.0, bound `0.0.0.0:11434` with a
   Windows Firewall rule admitting `192.168.0.63` and nothing else. Verified
   from Venus at 100% GPU on an RX 9070 XT, 52 tok/s on `qwen3:14b`.

**Something is routed to it as of that evening: vision.** `qwen2.5vl:7b` runs
there, and `KAI_VISION_BASE_URL` sends every picture to it, so the 3080 keeps
`qwen3:14b` resident instead of trading it away. Chat still lands locally, though **not because the
registry says so** — both nodes serve the same chat model and probe within noise
of each other, so `best_for` names either one depending on the refresh. Chat is
local because `/chat` does not consume the router at all. See the measurements
in [`router.md`](router.md).

That is the shape of the answer: **a second node earns its place by serving what
the first cannot**, not by being another copy of it. 16 GB against 12 GB is the
room, and vision is the first thing put in it.

What remains open is smaller and duller: **an address Kai can rely on.**
`192.168.0.136` is a DHCP lease, and a node that vanishes because a lease moved
reports `offline` with a perfectly accurate `error` that explains nothing. A
reservation on the ASUS closes it.
