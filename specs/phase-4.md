# Phase 4 — The Companion

> The master plan for what comes after the web UI, from the owner's post-UI
> document (2026-09-09). Individual module specs are written when each module
> is started, in the workflow [`README.md`](README.md) describes; this file
> exists so the sequence and its reasoning survive between sessions, exactly as
> [`phase-3.md`](phase-3.md) does for Modules 22-31.

## The change of question, again

Phase 3 asked whether the subsystems could work together to produce an actual
Kai experience. They can: Modules 0-32 are built, and `/chat` is a surface a
person uses from a phone.

Phase 4 asks something harder.

> **The web console can talk to the AI, but Kai still behaves too much like a
> conventional LLM chatbot.**

There is a distinction this phase turns on, and it is the same one that has
produced nearly every real defect found this week:

- having the modules **built**, and
- having those modules **integrated into Kai's continuous personality,
  decision-making and behaviour**.

So the next phase is not more modules. It is turning the modules that exist
into one coherent companion.

## The goal, stated plainly

Kai should feel less like *"a website where I talk to an AI"* and more like
*"an AI companion that lives alongside me"* — one that knows who it is,
understands who Kaiwen is, perceives its environment, holds a consistent
personality, expresses emotion, remembers, develops over time, and can help
manage and improve its own system.

**A persistent character, not a prompt wrapped around an LLM.**

## A note on the numbering

The source document numbers its own stages Phase 1-16. This repository already
uses "Phase 3" to mean Modules 22-31, so those stage numbers are kept as
*section* headings below rather than promoted to repository phases. When a
stage becomes real work it gets a module number and a spec, like everything
else.

## The architectural principle, and the thing not to get wrong

**Do not read "AI brain" and "visual companion" as two independent systems.**
They are strongly integrated, and separated only into layers with clean
interfaces.

| Layer | Owns |
|---|---|
| **Brain** | reasoning, decisions, understanding the user, context, memory retrieval, personality, identity, emotion, planning, agent actions, vision *interpretation* — deciding what Kai wants to do |
| **Companion** | rendering, animation, facial expression, body language, movement, positioning, desktop presence, lip-sync, effects — how that intention is expressed |

> **The brain decides WHAT. The companion decides HOW it is expressed.**

The brain decides *"I'm pleased Kaiwen finished the project."* The companion
turns that into a smile, brighter eyes, a voice tone, perhaps walking toward
the screen Kaiwen is using.

It runs both ways. A camera sees something, the vision system interprets it,
the brain receives a perception and decides what it means, and the companion
reacts. **Architecturally separate, functionally integrated.**

## The stages

### 1 — Finish and stabilise the UI ← *we are here*

The web console is the development and control interface while the deeper
companion system is built. Finish it; do not prematurely replace it.

Chat, agent controls, conversation history, status, error handling, module
communication, configuration, debugging, API stability, clean frontend/backend
separation.

### 2 — Identity integration

Audit what exists before rebuilding. Answer *who is Kai?* once, canonically:
name, purpose, values, personality foundation, the relationship with Kaiwen,
communication style, temperament, boundaries, preferences, goals, principles,
self-concept — what Kai believes it is and what it wants to become.

Persistent. Kai must not reinvent its personality every conversation, and the
identity should reach the model **through the architecture** rather than as one
enormous static prompt.

### 3 — Personality system

Personality is more than instructions in a prompt. Three layers, kept apart:

- **Core personality** — stable. Curious, playful, calm, caring, analytical,
  independent, honest.
- **Behavioural tendencies** — how Kai normally acts. How it explains, how it
  reacts to mistakes, how proactive it is, how it jokes, how it shows concern.
- **Dynamic state** — mood, energy, excitement, focus, frustration, curiosity.

Recognisable, and still alive.

### 4 — Personality growth

Its own subsystem, and **not** random drift. The core stays stable while the
personality develops through experience, the way a long relationship does.

Kai can learn Kaiwen's preferences, communication style, humour, working
habits, what Kaiwen dislikes and appreciates. A ladder, with the rungs kept
distinct:

```
observed behaviour → learned preference → confirmed preference → core personality
```

**No single conversation may permanently redefine Kai.** Major changes need
approval. The goal is continuity *plus* development — the same Kai, grown.

### 5 — Memory + personality + emotion, connected

The modules stop existing independently and start being used together:

```
memory → personality → relationship → emotional context
emotion → behaviour
identity → decision-making
vision → perception → reasoning
interaction → memory → future behaviour
```

The worked example from the brief: Kaiwen once said he dislikes unnecessary
automatic changes. Later Kai finds a possible optimisation and says *"I found
something, but I won't change it automatically. Here's why I think it's
useful."* That is the difference between an agent and a personalised one.

### 6 — Companion controller

The embodiment layer. It receives structured state — `emotion`, `mood`,
`energy`, `attention`, `intent`, `action`, `speech`, `expression`, `movement`,
`location`, `interaction_target` — and turns it into animation, expression, eye
movement, idle behaviour, positioning, voice and lip-sync.

**The model never touches raw animation coordinates.** Brain → high-level
intent → controller → animation. *"Walk to monitor 2"* becomes path, movement,
walk cycle, arrival, status. That is what lets the model change later without
rebuilding the character.

### 7 — The 3D character

```
design → modelling → rigging → facial rig / blendshapes → animation
      → real-time renderer → companion controller → brain
```

Blender, VRM workflows, Unity, Unreal, Godot or similar. Engine chosen on
performance, Linux/Windows support, transparency, multi-monitor, animation and
VRM support, complexity, GPU cost.

**The GPU renders; the model thinks.** Rendering is never the LLM's job.

### 8 — Desktop presence

Kai exists on the desktop rather than only in a chat window: transparent
always-on-top character, idle behaviour, walking, sitting, looking around,
sleeping, reacting to events, approaching the active application. Present
without the chat window open.

### 9 — A virtual home

The computer as a small world. Kai's room, main monitor, second monitor, the
gaming PC, the AI server, the music area, work area, chat area, notification
area. Logical locations mapped to monitors, windows, applications and regions —
not necessarily 3D rooms. Then *"go check the AI server"* means something.

### 10 — Multi-computer presence

The AI server does inference, memory and reasoning. The gaming PC does heavy or
additional models. A companion device eventually carries camera, microphone,
display and sensors. They talk over a secure network, and Kai stays **one
companion** regardless of which machine a part of it runs on.

### 11 — Vision as perception

First-class, not a toy:

```
camera / screen → vision → perception → brain → reasoning → decision → action
```

What application is open, what is happening on screen, objects, user activity,
visual events, its own surroundings — feeding real tasks.

### 12 — Voice and expression

Speech-to-text, text-to-speech, voice personality, lip-sync, facial expression,
emotional modulation, body language. Communication stops being text → text and
becomes perception → reasoning → emotion → speech + expression + movement.

### 13 — Autonomous behaviour

Notice something, remind, check status, observe, suggest, react, keep routines,
prepare information before being asked. **Controlled**, with the ladder kept
explicit:

```
observe → recommend → ask permission → execute
```

### 14 — Self-critique

Separate from personality growth. It asks *"how well am I functioning?"* —
response quality, errors, tool failures, latency, memory failures, repeated
mistakes, resource use, model performance, reliability, module health, hardware
utilisation, configuration.

### 15 — Upgrade advisor

Separate again, and asking a different question — *"how should Kai's technology
improve?"* A better model, a better fit for this hardware, an underused GPU, a
memory bottleneck, slow inference, an outdated dependency, a broken module, a
better vision/speech/embedding model.

> *"The current model is not fully using the GPU. Qwen3-20B may reason better
> and still fit in VRAM. Shall I benchmark it?"*

### 16 — The loop

```
experience → memory → self-critique → identify problem → propose improvement
          → test → user approval → deploy → observe → learn
```

Applied to both Kai's behaviour and Kai's technology, which remain
conceptually separate.

## The critical rule: self-upgrade must be safe

**Kai does not silently rewrite itself.**

```
detect → analyse → propose → explain why → estimate risk → ask
       → approve → checkpoint → sandbox → validate → deploy → monitor → roll back
```

Low-risk upgrades may become more automated later, but versioning, backups,
logs, rollback, testing and permission boundaries stay. Self-improvement *with*
human oversight, never uncontrolled self-modification.

This is the same trade the tool system already makes, and it is holding: every
write stops for a person, the confirmation token is the whole of the
permission, and refusing destroys it.

## Two kinds of evolution, never conflated

| | Personality growth | Self-upgrade |
|---|---|---|
| changes | preferences, tendencies, communication style, relationship, emotional patterns | models, software, hardware use, architecture, performance, tools, algorithms |
| asks | **who is Kai becoming?** | **how can Kai work better?** |

## The long-term architecture

```
                              ┌──────────────────┐
                              │       USER       │
                              └────────┬─────────┘
                                       ▼
                              ┌──────────────────┐
                              │    PERCEPTION    │
                              │ vision / audio   │
                              └────────┬─────────┘
                                       ▼
    ┌──────────────────────────────────────────────────────────────┐
    │                          KAI BRAIN                            │
    │   identity ── personality ── emotion ── memory                │
    │                          reasoning                            │
    │                       agent / planning                        │
    └───────────────┬──────────────────────────┬───────────────────┘
                    ▼                          ▼
        ┌───────────────────────┐   ┌──────────────────────┐
        │   COMPANION LAYER     │   │  SELF-IMPROVEMENT    │
        │ animation, movement,  │   │ self-critique,       │
        │ expression, voice,    │   │ upgrade advisor,     │
        │ desktop world         │   │ benchmarking,        │
        └───────────┬───────────┘   │ testing, rollback    │
                    ▼               └──────────────────────┘
        ┌───────────────────────┐
        │   3D KAI CHARACTER    │
        └───────────────────────┘
```

Perception feeds the brain, the brain drives the companion, and the companion
feeds back.

## Hardware philosophy

**Do not design Kai around needing an enormous model.** The current
`qwen3:14b` is enough to begin this integration work. The intelligence model
must be upgradeable independently of the companion:

```
qwen3:14b  →  same brain interface  →  same companion
larger model →  same brain interface  →  same companion
```

The character is not rebuilt because the LLM changed, and the character does
not decide which LLM Kai uses.

## Development philosophy: build vertically

Not *"finish every module first"* but *"connect the modules into one complete
experience"*. One whole vertical slice:

```
Kaiwen speaks → audio perception → Kai understands → memory retrieved
  → identity applied → personality shapes the response → emotion generated
  → brain decides → voice generated → expression changes → character speaks
  → the interaction is remembered
```

**That single slice is worth more than ten disconnected modules.**

## Priority order, after the UI

1. Audit and integrate what exists — identity, memory, emotion, brain, vision
2. Canonical identity and personality — make Kai behave consistently like Kai
3. Personality growth
4. Companion controller
5. The 3D character
6. Desktop presence
7. Virtual world and multi-monitor movement
8. Voice, expression, lip-sync
9. Vision and environment integration
10. Autonomous behaviour
11. Self-critique
12. Upgrade advisor
13. Controlled self-improvement

## The most important next step

**Do not start another module.** Once the web UI is finished, the first task is
an audit of Modules 0-32: how do identity, emotion, memory, vision, brain/agent
and the rest actually communicate today?

Then determine, for each:

1. what already works
2. what is implemented but **not integrated**
3. what interfaces exist
4. what interfaces are missing
5. what belongs in the core runtime
6. what stays an independent service
7. what needs redesigning
8. what merely needs connecting

**Do not rebuild what exists. Integrate and strengthen it first.** That audit
is the foundation of the next major version.

### The audit is done — [`docs/integration.md`](../docs/integration.md)

Run against the live system on 2026-09-09. Its headline answers this section's
first question before any code is written:

> **Kai's memory reaches the model through architecture. Kai's identity reaches
> it as a 513-character constant.**

Thirteen subsystems hold real data and participate. Five are built and reach
nothing: knowledge (10 endpoints, 0 rows, no writer), skills (0 registered),
speech (works, no caller), vision (disabled on a VRAM budget), events (inert by
correct default). One — personality — is *reachable* but not *architectural*,
which makes stages 2, 3 and 4 a redesign rather than a connection.

### How it started, by accident

Point 2 — *implemented but not integrated* — is the exact defect this project
keeps producing, and a week of looking for it found six:

| found | what it was |
|---|---|
| the orphaned router | Module 12 built, no caller |
| `Interface.from_audio` / `from_image` | exposed nowhere, still |
| the diary | written nightly, unreadable **by Kai** |
| conversation transcripts | stored, listed, unreachable by Kai |
| `delete_conversation` | in the store, tested, no route |
| the notification bridge | module, unit and allowlist — undocumented, pinned to a dead address |

A crude sweep for public callables with no caller elsewhere in `src/` returned
115 candidates. Most are false positives — FastAPI handlers, `Depends` getters,
Qt overrides — but the technique works, and the audit should start there rather
than from a blank page.

## Core philosophy

> Don't just make Kai smarter. Make Kai more like Kai.
>
> Don't just give Kai modules. Give those modules a shared identity and purpose.
>
> Don't just make Kai respond. Make Kai perceive, remember, feel, decide,
> express, grow, and improve.

Kai is **one continuous companion**, even though its intelligence, perception,
memory, embodiment and infrastructure are separate modules and services. The
architecture therefore prioritises integration, modularity, persistence, safety
and long-term evolution.
