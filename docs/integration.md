# The integration audit

> The task [`specs/phase-4.md`](../specs/phase-4.md) calls the most important
> next step: not *what has been built*, but **what is built and not integrated
> into Kai's continuous personality, decision-making and behaviour.**
>
> Measured against the live system on 2026-09-09, at `b897056`.

## How this was measured, so it can be redone

Four questions per subsystem, each answered from evidence rather than from the
specs:

| axis | how |
|---|---|
| **does it hold anything?** | row counts in the live database (against a copy) |
| **does it reach a turn?** | the assembled context and system prompt, dumped from a real build |
| **can Kai reach it?** | the registered tool list |
| **can a person reach it?** | `/openapi.json`, 92 endpoints across 22 tags |
| **does it act on its own?** | `/tasks`, plus the nightly thread |

Reproduce with `ContextBuilder(...).recall(...)`, `GET /tools`, `GET /tasks`,
and `sqlite3` counts on a copy of `~/kai/data/memory.db`.

## The scoreboard

Legend: **live** = holds real data and participates · **inert** = built and
reachable, holding nothing · **dark** = built, reaching nothing

| subsystem | holds | in the prompt | Kai can call | HTTP | acts alone | |
|---|---|---|---|---|---|---|
| brain | 647 generations | — | — | — | — | live |
| memory | 8 memories, 28 turns | **yes**, 899 chars | `recall_conversations` | 11 | distiller | live |
| personality | 1 profile, 4 layers | **yes**, ~900 chars | — | 2 | — | live, *structured* |
| diary | 3 entries | no | `read_diary` | 5 | nightly | live |
| tools | 8 registered | — | — | 2 | — | live |
| orchestrator | 8 runs | when active | — | 6 | — | live |
| planner | 10 plans | when active | `propose_plan` | 6 | — | live |
| governance | 25 audit rows | — | — | 4 | — | live |
| observability | 3,921 checks | — | — | 5 | every 30 min | live |
| tasks | 2 tasks, 1,672 attempts | — | — | 10 | itself | live |
| nodes | 1 node | — | — | 3 | every 5 min | live |
| router | — | — | — | 2 | — | live |
| outbound | 10 deliveries | — | — | 3 | on failure | live |
| speech | available | no | **no** | 1 | — | **dark** |
| **knowledge** | **0 entities, 0 relations** | wired, contributes nothing | **no** | 10 | — | **inert** |
| **skills** | **0 skills** | — | contributes nothing | 3 | — | **inert** |
| **events** | **0 events** | wired, contributes nothing | — | 3 | — | **inert** |
| **vision** | models on disk | no | **unregistered** | 3 | — | **dark** |
| **producers** | not installed | — | — | — | — | **dark** |

## What the audit found

### 1. Identity and personality are a static string — the exact thing the plan says they must not be

This is the headline, because it is the foundation stages 2, 3 and 4 all rest
on.

`GET /personality` returns a `profile` (name, role, formality, humour) and a
`system_prompt` built from it. That prompt is **513 characters, identical on
every turn**. There is no dynamic state, no separation of core traits from
behavioural tendencies, and no mechanism by which experience could change any
of it.

The plan asks for identity to reach the model *"through the system architecture
rather than relying entirely on a giant static prompt"*, and for personality to
be *"more than instructions in a prompt"*. Today it is precisely a prompt.

Meanwhile **memory reaches the same turn through architecture** — retrieved,
ranked, 899 characters of it, different every time. The machinery for doing
this properly already exists and personality does not use it.

**This is the first thing to build, and it is a redesign rather than a
connection.**

> **Started 2026-09-10.** The third layer now exists: `personality/mood.py`
> holds what Kai last felt and `ContextBuilder` carries it into the next turn.
> The general rule it establishes is the useful part — **stable identity in
> `message[0]`, anything that changes in the context block** — because the KV
> cache decides where a layer can physically live. Core and tendencies are
> still a rendered string; growth (stage 4) still has nothing.
>
> **2026-09-11.** Stated preferences now reach every turn in a block of their
> own. They did not before: ranked against topical memories they lost every
> time, at the highest importance there is, and lost harder as memory filled.
> That is the channel stage 4's ladder has to write into.
>
> **2026-09-11.** The writing end exists: `confirmed_at` gates it. Distillation
> proposes, a person confirms, and an inferred preference does not shape
> replies until they do — `specs/phase-4.md`'s "no single conversation may
> permanently redefine Kai", enforced rather than intended. The remaining rungs
> (learned → core, and personality *tendencies* as structure rather than a
> rendered string) are still ahead.
>
> **2026-09-13.** The second of those is done — Module 33. The four layers are
> distinct in code (`LAYER_OF`), over HTTP (`GET /personality` → `layers`,
> `changed_by`, `acting_traits`), and in the file. Identity gained `purpose`,
> `values` and `relationship`; conduct gained `proactivity` and `challenge`,
> which change what Kai *does* rather than how it sounds; and a trait is no
> longer a string but a name with a **strength**, which is the thing the
> learned → core ladder needs and could not have without this. Below 0.45 a
> trait is kept, served, and does not act. Only the ladder itself is left.
>
> **2026-09-13, later.** And now it is not — Module 34. The middle rungs
> (repeated evidence, confidence, promotion) are built, and the middle one
> needed no new machinery: `store()` already recognised a memory it held and
> threw away the fact that it had happened again. Evidence counts *distinct
> sources* so that one conversation distilled twice cannot promote anything.
> `GET /memory/candidates` reports what is ready; `POST /personality/traits` is
> where a person decides, and it asks for the adjective. **Section 1 of this
> audit is closed.**

### 2. Knowledge: ten endpoints, zero rows, and nothing that could ever write one

The knowledge graph is wired into `ContextBuilder` — every turn calls
`knowledge.context_for(prompt)`. It has 10 HTTP endpoints. It contains **0
entities and 0 relations**, and nothing in the turn path, the tool registry or
any scheduled task writes to it.

So it is not broken. It is a correctly-built subsystem with no inbound path at
all. The purest instance of *implemented but not integrated* in the system, and
it needs **one connection**, not a redesign: something that turns what Kai
learns into entities.

> **Closed 2026-09-10.** The nightly pass now feeds distilled memories to
> `learn`. The connection the design already anticipated: `learn` has always
> taken a `memory_id`. Only facts, projects and decisions qualify — see
> [`knowledge.md`](knowledge.md) for the measured reason summaries do not.

### 3. Speech works and nothing calls it

`faster-whisper` is installed, `Speech.available()` is `True`, and
`POST /chat/voice` transcribes and answers in one round trip at ~15× realtime.
No client calls it. `Interface.from_audio` and `from_image` are exposed
nowhere at all.

The blocker is not Kai: browsers refuse `getUserMedia` outside a secure
context, and the tailnet has no HTTPS certificate yet. **Connection, blocked on
one setting.**

### 4. Vision is off, and the caution is earned

`qwen2.5vl:7b` and `moondream` are on disk. Vision is disabled, so
`describe_image` is never registered and `/chat/see` has no model behind it.

The caution has a cause: routing once chose the vision model for chat, evicted
`qwen3:14b` from VRAM and put the whole system on the CPU.
`avoids_capabilities=("vision",)` fixed the routing, but `qwen3:14b` holds
**10.2 GB of 12 GB** resident — so vision is a *capacity* decision, not a flag.
**Needs a residency plan before it needs code.**

### 5. Skills: the registry is empty

`app.state.skills.tools()` contributes to every tool registry build and returns
nothing. `GET /skills` returns `[]`. Built, wired, unused — harmless, and worth
knowing before anyone counts it as a capability.

### 6. Events are inert by design, and the producer is not installed

Zero events. Both allowlists correctly default to empty, and
`KAI_EVENT_PRODUCERS` is unset, so the backend accepts nothing. The
notification bridge that would feed it is not installed on this host.

This is the one *dark* subsystem where the darkness is the correct default.

> **`/health` was wrong about this, and 2026-09-12 proved it.** The audit
> called the green light "a judgement, not a bug" — health is component
> liveness, deliberately cheap. Then the eGPU dropped off the bus and `/health`
> said `ok` through thirty hours of total outage while the checks failed every
> thirty minutes. It now reports failing checks too, from one indexed read, and
> still contacts no model.

### 7. Two schedulers, and one action in both

Autonomous work runs two ways:

- the **task engine** — `refresh-nodes` every 5 minutes, `self-check` every 30,
  1,672 attempts recorded, both `ok`
- a **bespoke nightly thread** — `nightly.start()`, doing diary catch-up and
  memory distillation at a target hour

`write_diary` exists as a *task action* as well, so the diary is schedulable
through both. Nothing is broken; the two mechanisms simply do not know about
each other. **Redesign candidate**, low urgency.

### 8. Memory is storing near-duplicates

Recalled on one real prompt:

```
- (fact) The user's sister is named Sam.
- (fact) The user's sister is called Sam.
```

Deduplication is exact-match on content. Two phrasings of one fact take two
slots in a recall budget of five, and both will be recalled together forever.
Embeddings are already computed for all 8 memories, so the means to detect this
exists and is not used at write time. **A connection, and a cheap one.**

> **Closed 2026-09-10.** `store` now recognises the same fact worded
> differently, at a threshold measured against this host's embedder rather than
> chosen — see [`memory.md`](memory.md). The interesting number is the 0.8143
> that must *not* merge: same subject, new information.

Existing near-duplicates already in the database are untouched. Nothing
rewrites memories behind the user's back, and `DELETE /memory/{id}` is how one
goes.

## The eight questions, answered

**1. What already works.** Brain, memory, personality-as-prompt, diary, tools,
runs, plans, governance, observability, tasks, nodes, router, outbound. Thirteen
subsystems holding real data and participating. The spine is sound.

**2. What is implemented but not integrated.** Knowledge (no writer), skills
(none exist), speech (no caller), vision (disabled), events (no producer),
`from_audio`/`from_image` (exposed nowhere). And, most importantly, personality
— *reachable* but not *architectural*.

**3. What interfaces already exist.** `ContextBuilder` is the integration point
and already has the right shape: it takes memory, knowledge, runs, planner and
events, assembles one block, and degrades honestly per source. `Interface` is
the single door for a turn. `AgentOutcome` carries executed tools, proposals and
pending writes back. These are good and should be built on rather than replaced.

**4. What interfaces are missing.** A writer into knowledge. A personality
*state* that a turn can update. A growth ladder — observed → learned → confirmed
→ core. Anything that lets an outcome feed back into identity. There is no
interface today by which a conversation could change Kai.

**5. What belongs in the core runtime.** Personality state, alongside memory —
it is consulted on every turn and must be as available as recall. The knowledge
writer, for the same reason.

**6. What stays an independent service.** The notification bridge (needs the
session bus), the desktop client, the eventual companion layer and character
renderer — everything the plan puts behind an intent interface. Ollama.

**7. What needs redesigning.** Personality, from a rendered string into a
structured, updatable state. The two schedulers, eventually.

**8. What merely needs connecting.** Knowledge (a writer). Speech (a caller,
after HTTPS). Memory dedup (embeddings it already has). `from_audio` /
`from_image` (or delete them). Vision (a residency decision).

## What this says to do next

The plan's priority 1 is *audit and integrate*; priority 2 is *canonical
identity and personality*. The audit says those are the same job, and that
personality is the load-bearing one:

> **Kai's memory reaches the model through architecture. Kai's identity reaches
> it as a 513-character constant.**

Everything stage 3 and 4 describe — core traits, behavioural tendencies, dynamic
state, a growth ladder with approval — needs somewhere to live before any of it
can be built. That is the next piece of work, and it is the first thing in this
project that is a genuine redesign rather than a missing wire.

The cheap connections — a knowledge writer, memory dedup by embedding — can
land alongside it and are worth doing first for the confidence they buy.
