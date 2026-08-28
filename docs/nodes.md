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

That `qwen3:14b` advertises `tools` matters more than it looks: Module 12 cannot
send a tool-calling request to a model that does not do tools, and now it does
not have to guess.

## Configuration

The machine Kai runs on is **not configured**. It is derived from the brain
settings, so Kai knowing about itself cannot drift from the model it is actually
using. Other machines are declared:

```bash
KAI_NODE_NAME=venus
KAI_NODES=gaming-pc=lm-studio@http://100.114.70.81:1234
```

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
| probe timeout | 2 s (`TIMEOUT_SECONDS`) |
| degraded above | 750 ms (`DEGRADED_ABOVE_MS`) |
| probing | sequential |

The probe timeout is deliberately not `BrainConfig.timeout`, which is 120 s. That
is right for generation — a long answer takes as long as it takes, and a cold
model spends ~7 s loading before it says anything — and completely wrong for a health check. A question that takes two
minutes to answer "no" is useless to a caller deciding where to send work.

750 ms is not trying to exclude the gaming PC on latency; the relay path is
86–95 ms and would pass. It is there to catch a node that is swapping, thermally
throttled, or busy doing something else.

Probing is sequential because the realistic node count is two and the worst case
is four seconds. A thread pool here would be machinery guarding nothing. If the
count ever reaches a dozen, `Registry.refresh` is the line to change.

## What would make the gaming PC worth routing to

Both of these, and neither is Kai's to do:

1. **A direct path.** The runtime currently reaches it only through Tailscale's
   Los Angeles relay at ~90 ms, and `direct connection not established`. Venus's
   own NAT is easy and has UPnP, NAT-PMP and PCP available, so the failure is on
   the other side.
2. **Something listening.** LM Studio binds to localhost by default; its network
   server has not been turned on. Ports 1234 and 11434 are both closed.

Until then it is a registered node that is permanently offline, which is a
perfectly good thing for Kai to know and exactly what this module is for.
