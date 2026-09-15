# Phase 5 — Kai v1.1: Character Integration

> The owner's plan, recorded 2026-09-14. Read
> [`phase-4.md`](phase-4.md) first; this is its successor and it changes what
> counts as progress again.

## The thesis

Thirty-eight modules exist. The integration layer works. The character layer
exists. The companion controller already has its interface: intent in, pose out.

**Do not build Module 38.** Building modules has been demonstrated and is no
longer the bottleneck. This project's own report says why:

> Nine capabilities were built, tested, documented — and reachable by nobody.
> Not one was caught by the test suite. Every one surfaced within minutes of
> somebody *using* the thing.

So the work is turning thirty-eight functioning pieces into **one character that
continuously perceives, remembers, thinks, acts, expresses itself, learns from
experience, notices its own problems, and proposes improvements.**

That is a v1.1, not a v2. Nothing below adds a subsystem.

## The order, and why it is this order

### 1 — Fix the physical seams first

Before touching personality. A foundation that cannot be trusted makes every
result above it ambiguous.

| | | state |
|---|---|---|
| A | Mount `srv-ai.mount` and `srv-media.mount`; verify backups actually run | **open** — needs a password |
| A | Verify Jellyfin stops reporting healthy with its library unavailable | open |
| B | Reserve `192.168.0.136` on the ASUS, so the second node is not pinned to a lease | open |
| C | HTTPS on the tailnet — closes the browser-microphone limit and makes voice *usable* rather than merely implemented | open |

Not exciting. The point is that everything after this is measured on a machine
whose failures are understood.

### 2 — Fix the router before it controls production traffic

The most important software task, and the one with a deadline attached: it is
harmless only while `/chat` does not consume the router.

Today it asks *which machine looks closest*. It must ask **which machine is
appropriate for this task.** Both machines now sit within probe noise of each
other, so "closest" picks at random — and picking the remote one costs a 7.7 s
model load while the correct model sits resident on the other.

The intended hierarchy:

```
capability → model residency → VRAM/RAM available → workload → latency → load
```

```
Vision request
      ↓
Does node support vision?
      ↓
Does node already have the vision model loaded?
      ↓
Is the required VRAM available?
      ↓
How busy is the node?
      ↓
Network latency
      ↓
Select node
```

This matters more with every machine added, and there will be more than two.

> **Built 2026-09-14** — capability, residency, displacement and latency:
>
>     present → already holding it → displaces least → nearest
>
> *VRAM available* could not be built as asked, because **no runtime reports
> card capacity**. What they report is `size_vram` per loaded model, so the
> ordering asks what a load would *displace* rather than what is free — a
> different question with a real answer, and the one that makes vision pick the
> idle card over the one holding the chat model.
>
> *Workload* remains absent: no runtime reports queue depth. With two machines
> and one user it costs nothing. See [`../docs/router.md`](../docs/router.md).

### 3 — Integrate Modules 33–37 into an ordinary conversation

The question is not whether they are built. It is whether **a normal turn causes
them to participate.** That is the test.

Personality must not be a database of traits. It must reach
context → reasoning → response → memory → mood → companion:

```
                     ┌──────────────┐
                     │   User turn  │
                     └──────┬───────┘
                            ↓
                    ┌───────────────┐
                    │ Context Engine│
                    └──────┬────────┘
                           ↓
             ┌─────────────┴─────────────┐
             ↓                           ↓
      Personality                    Memories
             ↓                           ↓
             └─────────────┬─────────────┘
                           ↓
                    ┌──────────────┐
                    │    Router    │
                    └──────┬───────┘
                           ↓
                       LLM turn
                           ↓
              ┌────────────┼────────────┐
              ↓            ↓            ↓
           Memory        Mood       Self-reflection
              ↓            ↓            ↓
              └────────────┼────────────┘
                           ↓
                 Companion Controller
                           ↓
                    expression / pose
```

That is the moment Kai stops being a collection of modules and becomes an agent.

### 4 — A real personality feedback loop

Growth must **not** mean *user says something → personality changes*. That is
trivially manipulable. It means evidence accumulating until it earns a rung:

```
Interaction → Observation → Evidence → Repeated pattern?
           → Confidence → Candidate trait → Growth rung → Personality update
```

Worked example:

```
Kai notices: the user repeatedly prefers concise explanations
   ↓  evidence accumulates, confidence = 0.82
   ↓  candidate: "communicates efficiently"
   ↓  growth: learned → developing
   ↓  future responses are naturally more concise
```

And the model is **not** simply told "you are concise". The personality system
supplies structured behavioural constraints. Told-traits drift between turns;
structured ones do not, which is the whole argument for Module 33.

### 5 — Make mood matter

The mood layer is live and Module 35 turns intent into a pose. Connect the
chain end to end:

```
"I finally got the GPU working!"   →  positive event  →  mood: excited
      →  response style: energetic  →  companion: smile, bounce

"Everything broke again."          →  mood: concerned →  response: calmer,
      supportive                    →  companion: concerned, less movement
```

The avatar stops being decoration and becomes **an external representation of
internal state**. That is the companion originally asked for.

### 6 — The companion's behaviour before its geometry

Do not open Blender yet. Module 35 separated controller from renderer on
purpose; take the benefit. Build a placeholder renderer first — 2D is fine:

```
idle · happy · sad · thinking · confused · excited · sleeping · listening · speaking
```

Then prove the chain `internal state → intent → animation state → render`.
Only then build the 3D character. This is what stops weeks of beautiful avatar
that integrates with nothing.

### 7 — Self-critique and upgrade advice: autonomous but bounded

```
Kai running → observability → self-critique → "what isn't working?"
   → upgrade advisor → candidate improvement → evidence and reason
   → low-risk: a proposed task    |    high-risk: ask the owner
```

**Kai never rewrites itself.** It may detect, reason, propose, explain and
prepare. A person approves the change. That is what the governance module was
built for, and this is the use it was waiting for.

### 8 — A real "daily life" test

The part this project is most missing. `pytest` is not the test; **living with
it for a day** is.

| scenario | what it must exercise |
|---|---|
| *"Good morning Kai."* | continuity, personality in the greeting, companion waking |
| *"Help me with this problem."* | router picks the right model, context, memory, personality in the phrasing |
| showing it an image | image → vision → context → brain → response → mood → companion |
| *"Remind me to check the server tonight."* | tasks reaching the agent loop |
| unplugging the GPU | does Kai *understand* the GPU went, explain it, and suggest the fix? |
| *"What have you noticed about yourself lately?"* | Modules 36 + 37 + personality + diary — not one LLM paragraph |

The last row is the acceptance test for this whole phase. The GPU row already
happened by accident on 2026-09-14, and the answer was no: observability noticed,
the watchdog behaved, and *Kai* had nothing to say about any of it.

## The roadmap

```
CURRENT KAI
    ↓  1. infrastructure — disks, DHCP, HTTPS
    ↓  2. router — residency-aware
    ↓  3. personality + mood, integrated
    ↓  4. growth + memory, integrated
    ↓  5. self-critique + upgrade advisor
    ↓  6. companion behavioural layer
    ↓  7. 3D renderer and an actual character
    ↓  8. real-world daily-life testing
KAI v1.1
```
