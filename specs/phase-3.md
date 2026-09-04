# Phase 3 — Integration

> The roadmap for Modules 22-31, from the owner's Phase 3 document
> (2026-09-04). Individual module specs are written when each module is
> started, in the workflow [`README.md`](README.md) describes; this file exists
> so the sequence and its reasoning survive between sessions.

## The change of question

Modules 0-21 built the subsystems. Every one of them works, is tested, and is
documented. What none of them does is add up to something a person uses.

So the question stops being:

> *"Can we build another subsystem?"*

and becomes:

> *"Can all these subsystems work together reliably to produce an actual Kai
> experience?"*

Everything below serves that second question. A module that adds a capability
without connecting one does not belong in this phase.

## A note on the numbering

The source document numbers this phase 21-30. Module 21 is already built and
shipped — Outbound Notification — so this file renumbers the phase to **22-31**
rather than reusing a number that means something else in `git log`. Nothing
else about the sequence is changed.

The same document's summary table lists Module 18 as "Terminal & Perception".
In this repository Module 18 is Inbound Events; perception is Module 8, Vision.
Module 27 below is the perception expansion the document intends, and takes
Module 8 as its starting point.

## The modules

| # | Module | What it is for |
|---|---|---|
| 22 | System Integration | Connect 11-21 into one end-to-end runtime |
| 23 | Kai Core Runtime | The thing that keeps Kai alive as a system |
| 24 | Unified API / Interface Layer | One consistent interface over every surface |
| 25 | End-to-End Agent Loop | The loop that makes Kai an agent |
| 26 | Persistent User Experience | The layer that makes Kai feel like Kai |
| 27 | Voice System | Voice as a first-class interface |
| 28 | Vision System | Module 8 expanded into a perception pipeline |
| 29 | Multi-Device Kai | Kai decides where computation happens |
| 30 | Reliability / Recovery | Break it on purpose, then recover gracefully |
| 31 | Kai v1 Release | Freeze the architecture; ship something usable |

### 22 — System Integration

Connect the subsystems into one runtime, along the path a request actually
takes:

```
User -> Interface -> Brain -> Router -> Orchestrator -> Memory/Knowledge
     -> Skills/Tools -> Execution -> Observation -> Evaluation
```

This becomes the central Kai loop.

### 23 — Kai Core Runtime

The thing that actually keeps Kai alive as a system: startup and shutdown,
service management, configuration, an event bus, inter-module communication,
health checks, state management, and graceful failure and recovery.

Instead of twenty modules that *can* work, one runtime that **runs them**.

### 24 — Unified API / Interface Layer

A consistent interface across chat, voice, vision, tools, automation and
external interfaces. The upper layers must not need to know whether something
is running on the MS-01, the gaming PC, or another machine.

### 25 — End-to-End Agent Loop

The important one:

```
INPUT -> UNDERSTAND -> RECALL -> PLAN -> SELECT MODEL -> SELECT TOOL
      -> EXECUTE -> OBSERVE -> EVALUATE -> UPDATE MEMORY -> RESPOND
```

This is where Kai starts feeling like an agent rather than a collection of AI
infrastructure.

Two things already written down bear on this module and should be read before
it starts. `docs/planner.md` explains why plan execution stops short today: an
agent taking many actions without a human between them needs scoped approval, a
real audit trail, and a way to stop a plan mid-flight — *a different design, not
more code*. And `docs/tools.md` records that the agent loop runs READ tools
only. This module is where both of those get answered deliberately, or it is
where they get answered by accident.

### 26 — Persistent User Experience

Personality, conversation continuity, preferences, interaction style, presence,
user-facing state, and long-running relationships between conversations and
tasks.

This sits **above** the infrastructure rather than being scattered through it.

### 27 — Voice System

```
Microphone -> VAD -> STT -> Kai Brain -> Response -> TTS -> Speaker
```

Eventually with interruption and barge-in, so nobody has to wait for Kai to
finish talking.

### 28 — Vision System

Module 8 expanded into a real perception pipeline:

```
Camera -> Frame Processing -> Detection -> Scene Understanding
       -> Temporal Context -> Kai
```

This is where the planned camera hardware becomes useful.

### 29 — Multi-Device Kai

Where the MS-01, the gaming PC and a future physical device pay off: Kai
decides **where computation happens** rather than a person deciding by hand.

Modules 11 and 12 already route by capability rather than by machine name, and
`docs/network.md` records why the gaming PC is usually unreachable. This module
inherits both facts rather than rediscovering them.

### 30 — Reliability / Recovery

Before calling Kai real, deliberately try to break it, and require graceful
recovery from each:

- the model goes offline
- the GPU is unavailable
- the network disappears
- a tool crashes
- a tool returns malformed output
- the memory database is unavailable
- a task is duplicated
- a long-running task is interrupted
- the machine reboots

### 31 — Kai v1 Release

Freeze the architecture and build the first genuinely usable Kai. **Not
"everything imaginable."** A defined v1:

> Kai can converse, remember, reason, use tools, execute tasks, see through a
> camera, use multiple machines and models, and recover from common failures.

## How this phase relates to the build order

`CLAUDE.md` sequences infrastructure and is at its final item. These modules are
all build-order item 11, as Modules 0-21 were. The gates that still apply are
the ones already written down: no remote model execution beyond what
`docs/network.md` supports, and no autonomy beyond what the approval model in
`docs/planner.md` can actually carry.
