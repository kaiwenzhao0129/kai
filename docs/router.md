# The router

Module 12. Which model, on which machine, answers a request.

Specification: [`specs/12-router.md`](../specs/12-router.md).
The measurements it is built on: [`network.md`](network.md).

## What changed

Module 1 made the model swappable. This makes the choice *per request*:

```
"explain quantum physics"  →  a general model
"fix my Python"            →  a coding model, if one is present
"is this spam?"            →  the smallest thing that answers
"what am I looking at?"    →  nothing, today. Say so.
```

## It is not a model

Asking a model which model to ask is a second inference before the first, on
the latency path, to answer a question rules answer exactly. Routing here is
deterministic — same task, same registry, same route, every time — and every
route carries a sentence saying why:

```
qwen3:14b on local (soonest node that can serve conversation; local is online at 4ms,
already holding it)
```

That sentence is not decoration. "Why did it use the small model" is the first
question anyone asks the first time an answer disappoints them, and a route that
cannot be explained cannot be debugged.

## The ordering comes from the measurements

`docs/network.md` measured the local node at 1–17 ms and the second machine at
86–95 ms through a Tailscale relay. They were not peers, so:

> **Prefer the closest node that can do the job. Go further only when the near
> one cannot.**

No threshold constant, nothing to tune. A merely adequate model on the local
machine beat a better one across the relay, because that is what the numbers
said.

**The numbers changed on 2026-09-14, and they broke the rule's assumption.**

The gap this ordering was designed around — 1–17 ms against 86–95 ms, two orders
of magnitude — is gone. Both nodes now answer a probe in low single-digit
milliseconds. Eight consecutive refreshes:

| refresh | `local` | `gaming-pc` | winner |
|---|---|---|---|
| 1 | 3.5 | 3.1 | gaming-pc |
| 2 | 3.9 | 3.5 | gaming-pc |
| 3 | 2.7 | 2.2 | gaming-pc |
| 4 | 2.6 | 2.2 | gaming-pc |
| 5 | 3.4 | 3.5 | local |
| 6 | 2.0 | 2.4 | local |
| 7 | 3.5 | 2.7 | gaming-pc |
| 8 | 2.9 | 2.1 | gaming-pc |

**The remote machine wins most refreshes**, and the distributions overlap: this
is noise, not a preference. "Prefer the closest node" now decides conversation
by coin-flip between two machines — and the local Ollama is containerised, so a
probe pays a bridge hop that the direct LAN connection to the Windows host does
not. The probe is measuring the wrong thing honestly.

**It measured reachability, not cost.** `local` holds `qwen3:14b` resident at
10.41 GB; a first call to `gaming-pc` took **7.7 s** to load the same model
before emitting a token. An empty `/api/tags` round trip cannot see that
difference, and at this distance nothing else in the old ordering could either.

### So residency was ranked above distance

Built the same day, before anything wired `/chat` through the router. The probe
now asks `GET /api/ps` as well as `GET /api/tags` — what is *installed* and what
is *loaded* are different questions, and only the second predicts a 7.7 s wait.
The ordering became:

    present  →  already holding the model  →  near

Against the live machines, under the condition measured above (the remote node
probing 0.4 ms faster, which happened in six refreshes out of eight):

| | chooses | then |
|---|---|---|
| before | `gaming-pc` — nearest | waits **7.7 s** for a load |
| after | `local` — *"already holding it"* | answers |

Three details worth keeping:

- **`loaded` has three states and they are not collapsed.** `True`, `False`, and
  `None` for a runtime that did not say. An older LM Studio that reports nothing
  ranks ahead of a node that reported *cold*, because it might be holding the
  model — it is penalised for being cold, never for being quiet.
- **Status still leads.** A model in VRAM on a node that is swapping is not a
  bargain, so a `degraded` node holding it loses to an `online` node without it.
- **The probe never fails because of this.** If `/api/ps` does not answer, the
  node is still up and residency is simply unknown. A health check that invents
  an outage from a missing optional endpoint would be worse than no health check.

### Displacement, which is not the same as free VRAM

Added straight after residency, and named for what it actually measures.

`specs/phase-5.md` asks for a *VRAM available* term. **That number does not
exist.** Neither Ollama nor LM Studio reports how much VRAM the card has, so
"will this fit" is unanswerable from a probe, and estimating capacity from model
sizes would produce a figure that looks like evidence and is not.

What *is* reported is `size_vram` per loaded model. So the question the ordering
asks is not "is there room" but **"how much would this load have to push out"**:

    present → already holding it → displaces least → nearest

Zero when the model is already loaded, because nothing moves. Otherwise
everything that node currently holds, since a load that does not fit evicts by
least-recently-used and the router cannot see which victim it would take.

This is the term that fixes vision. Before it, asking for vision picked `local`
— both machines had `qwen2.5vl:7b` cold, so distance decided, and loading 6 GB
on the 3080 would evict `qwen3:14b` and charge the next typed question 9.1 s.
With it, measured against the live machines:

```
local      2 ms   holding 10.48 GB
gaming-pc  4 ms   holding  0.00 GB

vision  ->  gaming-pc   "would load it first"
chat    ->  local       "already holding it"
```

Two different tasks, two different machines, each for a stated reason.

**The asymmetry is deliberate.** A node that reports no VRAM numbers scores
zero and looks attractive — the same as a genuinely empty one. That is the safe
direction: being wrong costs a reload, not a wrong answer.

### What is still missing

**Workload.** Neither runtime reports queue depth, so a node already generating
for somebody else looks identical to an idle one. With two machines and one
user this costs nothing; it is the next term to add when either number grows.

**Work leaves this machine only when somebody asks for that.** `Priority.QUALITY`
inverts the ordering — suitability leads, distance becomes a tiebreak — and it
is the only path by which a request goes remote:

| task | route |
|---|---|
| `CODING` | `qwen3:14b` on **venus** — adequate and near |
| `CODING`, `QUALITY` | `qwen3-coder:30b` on **gaming-pc** — better and far |

## Hard filters, and one soft ranking

**Hard** — reasons a model *cannot* do the work:

- the capability the task needs, **as reported by the node**, never as configured
- `tools`, when the request will call tools
- context length, when both numbers are known
- a pinned model actually being present

**Soft** — reasons one model is a *better* choice: name preference from the
rules table, then context, then size.

Rules live in [`rules.py`](../src/kai/router/rules.py) as a table rather than a
tree of `if` statements, because routing decisions get argued about and a table
can be read, diffed and tested.

Nothing in that table names a machine. Rules describe what a *model* must do;
which machine has one is the registry's business. Hard-coding "coding goes to
the gaming PC" would break the moment that machine is off — which, per
`docs/network.md`, is most of the time.

## It returns nothing rather than something wrong

If no present model reported the capability, the answer is `None`. Not the
nearest plausible model in the hope it copes — that turns "no vision model is
installed" into a confusing answer about an image nobody looked at.

An **unknown** context length is not a failure either, and not permission to
assume it fits. The router checks what it was told and does not invent a pass.

## A parameter count is not a size hint

The first version of the classification rule preferred model names containing
`1b`, `3b`, `4b`. `qwen3:14b` contains `4b`, so a rule meant to find the small
model reliably found the large one.

Sizes now come from the number the node reports. Guessing them from the name is
worse data, badly parsed.

## Using it

```bash
curl -X POST localhost:8000/route -d '{"kind": "coding"}'
curl -X POST localhost:8000/route -d '{"kind": "coding", "priority": "quality"}'
curl -X POST localhost:8000/route -d '{"kind": "chat", "needs_tools": true}'
curl localhost:8000/route/capabilities
```

`POST /route` decides without doing — it does not probe and it sends nothing. A
routing question should be cheap enough to ask about every request. `chosen` is
`null` when nothing can serve the task, and `alternatives` is the failover order,
so a caller whose node dies has somewhere to go.

## What it routes to today

On the real registry, with both machines answering (as of 2026-09-14 evening —
`local` at 3 ms, `gaming-pc` at 4 ms, both serving `qwen3:14b`):

| task | route | failover |
|---|---|---|
| chat, reasoning, coding, classification | `qwen3:14b` on **whichever probed faster** | the other node |
| embedding | `embeddinggemma:latest` on venus | — |
| vision (as the router sees it) | `qwen2.5vl:7b`, node varies | `moondream:latest` on venus |
| vision (as it actually runs) | `qwen2.5vl:7b` on **gaming-pc**, by `KAI_VISION_BASE_URL` | none |

Two things in that table are new as of 2026-09-14 evening.

**There is a failover column at all.** `alternatives` has always been returned;
until the second node answered, it never contained another machine. A caller
whose node dies now has somewhere to go, which is what the field was for.

**The first row is not a typo.** See the measurements above: the two nodes are
within noise of each other, so which one the router names for chat varies
between refreshes. It changes no behaviour today because chat does not consume
the router.

**Vision is switched on, and it is the one thing that leaves this machine.**
`VisionConfig.model` was empty for as long as a vision model could not fit in
12 GB beside `qwen3:14b`. `KAI_VISION_BASE_URL` now names the second node, where
`qwen2.5vl:7b` sits on an idle 16 GB card, so a picture is described in 0.51 s
and the 3080 never gives up the chat model. See `specs/phase-4.md` item 12 and
`docs/vision.md` for the measurements.

Worth noting what this is *not*: it is not the router sending vision work
across. Module 8 calls its configured backend directly, and this is a base URL
in `.env`. The router agrees with the outcome — ask it for vision and it names
the same node — but nothing yet consumes its answer. That seam is still open.

Every completion task lands on the same model because it is the only one
installed. That is the router working, not the router being pointless: the
capability filter is already keeping chat away from the embedding model, and
the day a second model arrives the table decides between them without any other
code changing.

## The gap this leaves

**The router can name a destination the brain cannot reach.** `Runtime` includes
`lm-studio`, because the registry can probe one. `brain.adapters.PROVIDERS` is
`("ollama", "echo")`. So a route naming an LM Studio node is currently a
decision nobody can act on.

That is deliberate — Module 12's spec makes transport a non-goal, and the
adapter belongs to Module 1 — but it means **routing to the gaming PC needs an
LM Studio adapter before it needs anything else**, on top of the two network
fixes in `docs/network.md`. A test pins the gap so whoever closes it deletes
that test rather than discovering the problem at runtime.

## What it does not do yet

Phase 18 adds an explicit Deep Think path alongside this router. It is disabled
by default and does not change ordinary chat routing: both `vision-only` and
the future `vision-deep` Gaming PC role remain excluded from the general chat
candidate set. The deliberate Deep Think request uses the configured PC model
only after a definite idle workload signal and GPU lease; otherwise Venus
answers with a visible notice. See
[the local handoff](phase-18-local-handoff.md) for the configuration and limits.

- **Nothing consumes it.** Chat still uses the configured brain directly.
  Wiring the request path through the router is worth doing when there is a
  second local model to choose between; today it would change no outcome and
  add a moving part.
- **No learning.** Performance history needs history. The rules are the whole
  policy, and they are meant to be edited.
- **No workload awareness.** A node that is present but already busy looks
  identical to an idle one. Fixing that needs the runtimes to report queue
  depth, which neither currently does.
