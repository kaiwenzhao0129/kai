# Phase 4 — The Companion

> The master plan for what comes after v1.0.0, from the owner's post-v1
> document (2026-09-13). Individual module specs are written when each module
> is started, in the workflow [`README.md`](README.md) describes; this file
> exists so the sequence and its reasoning survive between sessions, exactly as
> [`phase-3.md`](phase-3.md) does for Modules 22-31.

## Revised 2026-09-13, and the revision is the point

This document said, four days ago, that Kai had *"a bunch of modules that need
to be integrated"*. [`docs/integration.md`](../docs/integration.md) went and
measured that against the running system, and the description no longer fits.

> **Kai v1.0.0 has an integrated operating system. What it does not yet have is
> a fully developed character and embodiment on top of it.**

The hard integration work is done. Thirteen subsystems hold real data and
participate; the three that were dark are dark for reasons, not by oversight.
So the next phase is not another integration pass and certainly not another
module-building phase. It is:

```
Integration → Character → Growth → Embodiment → Autonomy → Self-improvement
```

That is a better position to be in than the one this file described on Tuesday,
and the change came from measurement rather than from planning harder.

## Where v1.0.0 actually stands

| | |
|---|---|
| 33 modules, 0&ndash;32 | built |
| 121 merged pull requests | 1,459 tests, 0 failing |
| 28,000 lines of Python | 27 documents, 37 specs |
| `qwen3:14b` on the RTX 3080 | 65&ndash;115 tok/s, 10.2 of 12 GB |
| memory, personality, mood, diary | live |
| knowledge graph | live, and now has a writer |
| router, orchestrator, agent loop, context | connected |
| voice | works; blocked on HTTPS for a browser microphone |
| vision | exists, disabled &mdash; a VRAM decision |
| multi-device, reliability, console | live |
| self-improvement infrastructure | exists, currently blocked by stalled sessions |

## 1 — Finish the remaining v1 seams

Before any major new functionality. Four things, and the ordering matters
because the third and fourth affect what it is safe to build next.

1. **HTTPS on the tailnet.** Unlocks browser microphone access and therefore
   makes the voice interface usable at all. *Blocked on the Tailscale admin
   console — `CertDomains: None`.*
2. **The stalled task sessions.** Orphaned runs hold the concurrency cap, and
   the self-improvement loop is one of the things being blocked. **Fix this
   before building more automation** — there is no sense adding to a queue that
   cannot drain. *Blocked on the /tasks UI.*
3. ~~**Enable the mood layer.**~~ **Done 2026-09-14.** `KAI_BACKEND_MOOD=true`
   on the host. Verified on the live device bus rather than asserted: good news
   produced `relaxed`, a report of lost work cleared it, and no marker reached a
   client. Turning it on also found a real fault - on non-streaming `/chat` the
   mood was applied *after* `busy()` released, so the face returned to rest
   before it brightened, which is the delayed reaction `backend/mood.py`
   explicitly argues is worse than none. It needed the companion controller to
   be visible at all.
4. **Off-machine backups.** Both disks are in the same machine. Infrastructure
   protection rather than an AI feature, and it should be done *before* Kai
   becomes more autonomous. *Needs a destination.*

## 2 — Structured personality

The biggest missing piece, and the first major post-v1 feature.

Personality today is a rendered string plus a mood. That works and it is not
enough. **Extend the existing system; do not replace it.**

### Identity ≠ Personality ≠ Mood

They interact and they are not the same thing, and keeping them apart is what
makes the rest of this plan buildable.

**Core identity** — name, purpose, self-concept, core values, the relationship
with Kaiwen, fundamental behavioural principles, long-term goals.

**Core personality** — traits that change very slowly: curiosity, humour,
patience, confidence, empathy, seriousness, playfulness, independence.

**Behavioural preferences** — how Kai tends to behave: communication style, how
proactive it is, how it explains things, how it handles mistakes, how it
approaches problems, **when it should challenge Kaiwen, and when it should be
quiet**.

**Dynamic state** — mood, energy, focus, excitement, frustration, curiosity,
attention.

> **Built 2026-09-13 — [Module 33](33-structured-personality.md).** All four
> layers are now distinct in code (`LAYER_OF`), in the file, and over HTTP.
> Identity gained `purpose`, `values` and `relationship`. Core personality is
> no longer a tuple of strings: a trait is a name and a **strength**, and below
> 0.45 it is kept, served, and does not reach the model — the same bargain
> `confirmed_at` makes for preferences. Behavioural preferences gained
> `proactivity` and `challenge`, which change what Kai *does*. Dynamic state
> needed nothing and was left alone.
>
> The strength is the load-bearing part: §4 needs *repeated evidence* to move
> something gradually, and a string has nowhere to put "seen four times".

### Where each layer can live

Decided by volatility, because that is what the KV cache dictates: stable
identity belongs in `message[0]`, anything that changes belongs in the context
block. See [`docs/personality.md`](../docs/personality.md).

## 3 — Personality should act, not merely be described

The fundamental goal, and the distinction the whole phase turns on.

Not *"here is Kai's personality prompt, follow these rules"* but **Kai has an
internal representation of who Kai is, and that representation influences
decisions** — word choice, tone, initiative, reactions, emotional expression,
decision-making, interaction style.

The model still generates the response. The Kai state becomes part of the
context that informs it. That is the difference between **role-playing a
character** and **consistently behaving as that character**.

## 4 — Personality growth

Allow Kai to become *more Kai* over time. Not random change; not rewriting the
identity every day.

```
Observation
    ↓
Candidate preference or trait
    ↓
Repeated evidence
    ↓
Confidence increases
    ↓
Proposed personality change
    ↓
Kaiwen confirms
    ↓
Becomes learned personality
```

**Two gates, in series.** `confirmed_at` says a preference may shape replies;
being a candidate says it may become part of who Kai is. A preference not
trusted with one reply is not trusted with every reply, however often it has
been noticed.

> **Built 2026-09-13 — [Module 34](34-personality-growth.md).** The whole
> ladder now runs. The middle rung turned out to need no new machinery: its raw
> material was already being produced and discarded, because `store()`
> recognised a memory it held and forgot that it had happened again.
>
> Evidence counts **distinct sources**, not occasions, and that is the design
> rather than a detail. `distil()` is idempotent only *in practice*, so one
> conversation distilled twice produces near-duplicates — and a naive counter
> would let a single conversation reach the threshold on its own, which is the
> one thing this document forbids. A primary key on `(memory_id, source)`
> enforces it instead of a caller remembering to.
>
> There is no separate confidence score, and there should not be: it would be a
> monotone function of an integer. `EVIDENCE_TO_PROMOTE = 3` — one is the
> observation, two is a coincidence, three means it keeps happening.
>
> The adjective comes from a person. A preference is a sentence and a trait is
> an adjective; that is a judgement, and it is the one piece of judgement in the
> ladder that stays with Kaiwen.

### Learned → core

A preference confirmed repeatedly should become part of who Kai is, rather than
staying a line in a list.

```
Observed    Kaiwen prefers concise technical explanations
Repeated    seen across many conversations
Candidate   proposed as a trait rather than a preference
Confirmed   Kaiwen agrees
Learned     behaviour adapts automatically
Eventually  part of how Kai understands communicating with Kaiwen
```

This is what creates continuity — the same Kai, grown.

## 5 — One behaviour loop

The modules stop being neighbours and start being a circuit:

```
Experience → Memory → Context → Identity → Personality → Mood
          → Reasoning → Response/Action → New experience
```

## 6 — The companion layer

Where the project stops being an AI agent and becomes an AI companion. **Not a
separate application** — Kai's embodiment.

```
                 KAI BRAIN
                     │
        ┌────────────┼────────────┐
        ↓            ↓            ↓
     Memory      Personality    Emotion
        └────────────┼────────────┘
                     ↓
                 Decision
                     ↓
              Companion API
                     ↓
        ┌────────────┼────────────┐
        ↓            ↓            ↓
    Expression    Movement      Voice
                     ↓
             3D KAI CHARACTER
```

And in the other direction, because perception is not a side feature:

```
Vision / camera → Perception → KAI BRAIN → Decision → Companion
```

## 7 — The companion controller, before any 3D

Define the interface first. The brain produces high-level intent:

```
emotion      = happy
expression   = smile
action       = walk
destination  = secondary_monitor
attention    = screen
```

The controller turns that into animation. This is the decision that lets the
LLM, the character model, the renderer and the animation system each be
replaced without rebuilding Kai's brain — so it is worth designing slowly and
is the first thing to get right in this half of the plan.

> **Built 2026-09-14 — [Module 35](35-companion-controller.md).** The line is
> drawn and `kai/companion/` is a pure function that imports nothing from the
> backend, with a test asserting it — because the way this boundary dies is
> somebody importing the device bus "just to read the current state".
>
> Three of the five fields above are built: `emotion`, a new `expression` that
> is *not* the same thing, and `attention` as a **place** rather than radians.
> `action` and `destination` are not, and deliberately: nothing walks anywhere
> yet, and an enum with no producer and no consumer is this project's
> characteristic defect. They arrive with the thing that moves.
>
> The composition that justified the module: neutral-while-thinking must not
> look identical to neutral-while-idle, and neither end can decide that —
> `lookUp` is a blendshape the brain has never heard of, and "is thinking" is a
> state the renderer is not told the meaning of.

## 8 — 3D Kai

```
design → 3D model → rig → facial rig/blendshapes → animation
      → real-time renderer → companion controller → Kai
```

Blender in the creation pipeline; an appropriate real-time engine at runtime.

**Do not tie Kai's identity to the 3D model.** Kai remains Kai if the character
is replaced.

## 9 — Desktop presence

Exist on the desktop: idle, walk, look around, react to notifications, react to
Kaiwen, move between screens, express emotion, speak, sleep, and perform small
autonomous behaviours. This is when Kai stops feeling like a web application.

## 10 — Kai's house

The computer environment as a formal concept — logical locations the companion
understands, not a simulated building:

```
Kai's world
├── Main monitor  — chat area, work area, game area
├── Second monitor — media area, utility area
├── AI server
├── Gaming PC
└── Physical companion device
```

Then *"go check the AI server"* becomes an actual behaviour.

## 11 — Multi-computer Kai

Module 29's infrastructure already puts this partly in place. The MS-01 carries
memory, agent work and heavy inference; the gaming PC adds compute and
graphics; a future device carries camera, microphone, display and sensors.

All of it is **one Kai**, not several.

> **Half-built 2026-09-14.** The gaming PC moved into the same house, and now
> runs Ollama on an RX 9070 XT as a registered node — online at 4 ms, serving
> `qwen3:14b`. Two nodes report present for the first time.
>
> It carries no work yet, and saying so is the point: both machines serve the
> same model, so the nearer one takes every request. *Reachable* is not *used*,
> and a node count is not a capability.

## 12 — Vision, solved by routing rather than by force

The current constraint is hardware: `qwen3:14b` holds 10.2 of 12 GB.

**Do not force vision onto the 3080 because the module exists.** Use the
architecture already built:

```
Router → node selection → vision-capable compute → vision model → Kai context
```

This is exactly where multi-device earns its place, and it means the language
model does not have to be replaced to make the companion work.

> **Done 2026-09-14, the same evening the second node came up.** Not by a new
> module — by `KAI_VISION_BASE_URL=http://192.168.0.136:11434` and a
> `qwen2.5vl:7b` pulled onto that machine. Measured: a picture described in
> 8.2 s cold and **0.51 s** warm, the 3080 holding `qwen3:14b` at 10.41 GB
> throughout, and ordinary chat immediately afterwards answering in 0.40 s
> instead of waiting 9.1 s for a reload.
>
> The constraint this item was written against — `qwen3:14b` holding 10.2 of
> 12 GB — turned out to be a statement about one machine rather than about the
> system, and the fix was the sentence above rather than a replacement model.
> *"The language model does not have to be replaced to make the companion work"*
> is now measured rather than argued.
>
> It is also the answer to what a second machine is *for*. The obvious use was a
> larger chat model; that would have competed with one already answering in
> 2 ms. Vision added what Kai could not do at all, on a card that was idle.

## 13 — Voice

Once HTTPS is fixed:

```
microphone → speech recognition → Kai brain → response
          → TTS → voice → lip sync → 3D character
```

Emotion should eventually influence the voice as well.

## 14 — Self-critique

Kai periodically asks *"is something wrong with how I am functioning?"* —
errors, failed tools, slow responses, memory failures, repeated mistakes, model
performance, GPU and VRAM, module health, scheduler health, vision and voice
availability, user feedback.

**It generates findings. It changes nothing.**

> **Built 2026-09-14 — [Module 36](36-self-critique.md).** Inside observability
> rather than as a new module, because observability already owns "what Kai
> records about its own behaviour" and this reads that record back.
>
> The gap it closes, measured on the host the day it was written: `/health` said
> `ok` while `brain-answers` had failed 62 of its last 100 runs and
> `brain-answers-quickly` had been unable to look at all in 63 of them. A
> verdict says nothing about the run before it, and no number of extra checks
> fixes that.
>
> Seven critics, thresholds measured rather than guessed. **Latency drift is
> deliberately absent**: the recorded durations mix a two-token probe with a
> full answer, so a window comparison would be a random number generator with a
> severity attached. It needs a call *kind* in the schema, which is a change to
> what is recorded rather than to what is read.
>
> Nothing is stored and there is no write in the file, so "changes nothing" is
> asserted by a test rather than promised. Severity orders a list and does
> nothing else.

## 15 — Upgrade advisor

Then Kai can say *"I noticed something"*:

> *"The current model is using most of the available VRAM, but your gaming PC
> has significantly more capacity. I recommend benchmarking a larger model
> there."*

> *"Vision is disabled because of VRAM pressure. I recommend routing vision
> inference to another node."*

> **Built 2026-09-14 — [Module 37](37-upgrade-advisor.md).** `analyse ->
> recommend -> explain`, stopping dead at *ask Kaiwen*: a recommendation carries
> no id, no token and no endpoint, and a test asserts the field set so adding
> one has to be deliberate.
>
> **The example above cannot be produced, and is not faked.** Nothing records
> VRAM capacity - a node reports its models, and a model's size is how big it
> is rather than how much room there is. So the briefing tells the model what it
> does not know: *"Never state a capacity, a speed or a price."* Making the
> sentence producible means recording capacity per node, which is a change to
> what is collected rather than to what is read - the same shape as the
> call-kind gap that keeps latency drift out of §14.
>
> Three rules hold it down: every recommendation cites a finding, no finding
> means no model call at all, and anything that does not map back to a finding
> is dropped rather than repaired. The first version called `brain.ask` and an
> existing guard caught it - an unrouted call is not recorded as a generation,
> which would have made the advisor's own calls invisible to the critique that
> reads them.

## 16 — The safety loop, which is not optional

```
detect → analyse → recommend → explain → ask Kaiwen → approve
       → backup → sandbox → test → deploy → monitor → roll back
```

Never:

```
Kai thinks something is better → Kai changes itself
```

At least not by default. This is the same trade the tool system already makes
and holds: every write stops for a person, the confirmation token is the whole
of the permission, and refusing destroys it.

## 17 — Two kinds of growth, permanently distinct

| | Personality growth | Self-upgrade |
|---|---|---|
| asks | **who am I becoming?** | **how can my system be better?** |
| changes | personality, preferences, communication style, relationship, traits | models, code, hardware allocation, tools, architecture, performance |

Both are growth. They are different systems and must stay so.

## Priority order

| | | |
|---|---|---|
| **1** | Finish the v1 seams | HTTPS, stalled sessions, ~~mood~~, backups |
| ~~**2**~~ | ~~Personality as structured state~~ | **done** — Module 33, 2026-09-13 |
| ~~**3**~~ | ~~Personality growth~~ | **done** — Module 34, 2026-09-13 |
| ~~**4**~~ | ~~Companion controller API~~ | **done** — Module 35, 2026-09-14 |
| **5** | 3D Kai | character, rig, expressions, animation — **now the target** |
| **6** | Desktop presence | Kai living on the computer |
| **7** | Virtual world | multi-monitor movement, Kai's house |
| **8** | Voice, lip sync, expression | making the character feel alive |
| **9** | Vision and perception | via routing, not via VRAM force |
| **10** | Autonomous companion behaviour | proactive interaction |
| ~~**11**~~ | ~~Self-critique~~ | **done** — Module 36, 2026-09-14 |
| ~~**12**~~ | ~~Upgrade advisor~~ | **done** — Module 37, 2026-09-14 |
| **13** | Controlled self-improvement | approved changes, tested and deployed |

## The central goal

> Kai should not merely follow a personality prompt. Kai should have a
> persistent identity, personality, emotional state, memories, experiences and
> learned characteristics that influence how Kai behaves.
>
> Kai should not merely appear in a chat window. Kai should have an embodiment
> that can see, speak, move, express itself and exist within the user's digital
> environment.
>
> Kai should not merely execute tasks. Kai should understand its own
> capabilities, notice its weaknesses and proactively recommend improvements.
>
> **And Kai should remain recognisably Kai while growing over time.**

That is the transition from **v1.0.0, an integrated AI system**, to **v2, a
genuine personalised AI companion**.

## What the last three weeks say about how to build it

One pattern produced nearly every real defect, and none of them were caught by
what is now 1,459 tests:

> **Built, tested, documented, and wired to fewer places than the claim
> implied.**

Nine of them: the orphaned router, `from_audio` exposed nowhere, a diary Kai
could not read, transcripts it could not reach, a `delete_conversation` with no
route, a notification bridge pinned to a dead address, a knowledge graph with
no writer, a confirmation check that could not fail, and a confirmation gate
that nothing announced.

Every one surfaced within minutes of somebody *using* the thing. That is the
argument for finishing a vertical slice before starting the next one — and for
the `/health` correction of 2026-09-13, where a green light stayed green
through thirty hours of total outage because it was wired to components rather
than to behaviour.
