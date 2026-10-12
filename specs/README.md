# Kai module specifications

For work after the Phase 13 local review, follow the
[Phases 14–19 daily-use roadmap](phase-14-19-roadmap.md). These phases improve
existing modules; their numbers are not new module numbers. Live machine work
retains the roadmap's explicit authorization gates.

Each module has a specification prompt that acts like a mini engineering
document. The workflow, per session:

1. Open the relevant spec.
2. Paste the global prompt below.
3. Paste the module prompt.
4. Ask the assistant to implement **only** that module.
5. Test.
6. Commit to git.
7. Move to the next module.

The point is to deny the assistant the freedom to invent architecture. "Build me
an AI assistant" produces inconsistent structure, mixed responsibilities, and
technical debt. One module at a time does not.

## Global prompt

```text
You are acting as a senior software architect and engineer helping me build a
local-first AI assistant called Kai.

Kai is a modular personal AI assistant designed to run primarily on my own
hardware. The architecture must remain independent from any specific AI model,
cloud provider, or framework. Each module must have a clearly defined
responsibility and communicate through clean interfaces.

Follow software engineering best practices:

- Write clean, maintainable Python code.
- Avoid unnecessary complexity.
- Do not combine unrelated modules.
- Explain architectural decisions.
- Add documentation.
- Add error handling.
- Add basic tests where appropriate.

Do not rewrite unrelated parts of the project.
Do not introduce dependencies without explaining why.
Prioritize long-term maintainability over quick solutions.
```

## Modules

| # | Spec | Depends on |
|---|---|---|
| 0 | [Project Foundation](00-foundation.md) | — |
| 1 | [Brain System](01-brain.md) | 0 |
| 2 | [Backend API](02-backend.md) | 0, 1 |
| 3 | [Desktop Interface](03-frontend.md) | 2 |
| 4 | [Speech System](04-speech.md) | 0 |
| 5 | [Memory System](05-memory.md) | 0 |
| 6 | [Tool System](06-tools.md) | 0 |
| 7 | [Planner](07-planner.md) | 5, 6 |
| 8 | [Vision System](08-vision.md) | 0 *(deferred)* |
| 9 | [Personality System](09-personality.md) | 1, 5 |
| 10 | [Diary](10-diary.md) | 2, 5, 9 |
| 11 | [Distributed Runtime](11-nodes.md) | 1 |
| 12 | [Intelligent Model Router](12-router.md) | 1, 11 |
| 13 | [Agent Orchestrator](13-orchestrator.md) | 1, 6, 7 |
| 14 | [Context & Memory Intelligence](14-context.md) | 5, 13, 15, 16 |
| 15 | [Knowledge System](15-knowledge.md) | 5 |
| 16 | [Skills](16-skills.md) | 6, 17, 19 |
| 17 | [Automation & Task Engine](17-tasks.md) | 13, 19, 20 |
| 18 | [Inbound Events](18-events.md) | 14, 17, 19 |
| 19 | [Safety & Governance](19-governance.md) | 6, 13 |
| 20 | [Observability & Self-Evaluation](20-observability.md) | 13, 19 |
| 21 | [Outbound Notification](21-outbound.md) | 17, 19, 20 |
| 22 | [System Integration](22-integration.md) | 11, 12, 13, 16 |
| 23 | [Kai Core Runtime](23-runtime.md) | 22 |
| 24 | [Unified API / Interface Layer](24-interface.md) | 22, 23 |
| 25 | [End-to-End Agent Loop](25-agent-loop.md) | 13, 24 |
| 26 | [Persistent User Experience](26-continuity.md) | 25 |
| 27 | [Voice System](27-voice.md) | 4, 24 |
| 28 | [Vision System](28-vision.md) | 8, 24 |
| 29 | [Multi-Device Kai](29-multi-device.md) | 11, 12, 22 |
| 30 | [Reliability / Recovery](30-reliability.md) | all |
| 31 | [Kai v1 Release](31-release.md) | all |
| 32 | [The Console](32-console.md) | 13, 19, 20 |
| 33 | [Personality as Structured State](33-structured-personality.md) | 9 |
| 34 | [Personality Growth](34-personality-growth.md) | 5, 9, 33 |
| 35 | [The Companion Controller](35-companion-controller.md) | 4 |
| 36 | [Self-Critique](36-self-critique.md) | 20 |
| 37 | [The Upgrade Advisor](37-upgrade-advisor.md) | 24, 36 |

Modules 0-21 built the subsystems. From 22 the phase is integration rather than
more subsystems — see [`phase-3.md`](phase-3.md) for Modules 22-31 and why the
question changes at this point.

**After that comes [`phase-4.md`](phase-4.md)**, the owner's master plan for
what follows the web UI: turning modules that are built into a companion that
is integrated — identity, personality growth, emotion, perception, embodiment,
self-critique and a supervised upgrade loop. It opens by saying not to start
another module, and why.

13 was built before 11 and 12 deliberately - it needed no hardware decision,
and both halves of it were already built and merely unconnected. 11's gate was
the network between the machines, now inspected and written down in
[`docs/network.md`](../docs/network.md); 12 is built on those measurements.

Model and runtime choices live in [model-stack.md](model-stack.md).

## How these specs relate to the build order

`CLAUDE.md` sequences **infrastructure**; these specs sequence **features**. They
are not the same track, and the build order says plainly: *do not jump to 9-11
while 2-8 are unbuilt.*

Every module here is build-order item 11. So each spec carries a **build-order
gate** stating what infrastructure it actually needs. Module 0 needs nothing and
can start today. Module 5 must not start before a backup strategy exists, because
it is the first module to create state that git does not protect.

Read the gate before starting a module.
