# Module 25 — End-to-End Agent Loop

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Module 24, which is built. It needs one door
before it can put anything new behind it.

---

## Two documents are out of date, and this module starts by saying so

[`phase-3.md`](phase-3.md) names this the important module and points at two
documents that bear on it. Both describe a system that no longer exists, and
building from them would have produced work that was already done.

**`docs/planner.md` says plan execution "deliberately is not wired up"**, and
that making it work needs *"scoped approval, a real audit trail, and a way to
stop a plan mid-flight."* All three exist:

| What it says is missing | Where it is |
|---|---|
| scoped approval | `Runs.queue` / `approve`, `ProposalState` (Module 13) |
| a real audit trail | `governance.audit_log`, append-only, indexed by tool and trace (Module 19) |
| a way to stop mid-flight | `Governor.stop()` and `EmergencyStopError` (Module 19) |

And execution *is* wired up: `POST /runs` starts and advances a run, and
`backend/actions.py` lets a scheduled task work an entire plan on its own.

**`docs/tools.md` says Kai "cannot yet complete a task end-to-end unattended."**
It can. A scheduled task starts a run, the run works every step, and the writes
it wants are collected for one batch approval. What remains true is the sentence
underneath: the loop runs READ tools only, and every change waits for a person.

Correcting both is part of this module. A standing brief that tells the next
session a subsystem is missing, when it is built and running, is worse than no
brief.

## The gap that is real

`routes/chat.py` never mentions the planner or the orchestrator.

Ask Kai *"prepare for my UCSD move"* in conversation and it produces one
paragraph, because a chat turn has exactly one shape: assemble, answer, record.
The machinery to do better is all present and reachable only by somebody who
already knows to `POST /runs` — which is to say, not by the person having the
conversation.

`docs/planner.md` frames this better than a diagram can: *"Prepare for my UCSD
move" is not a question with an answer. It is a thing with a middle.* Kai can
hold things with middles. It just cannot notice that it has been handed one.

Mapping `phase-3.md`'s loop against the code:

| Stage | State |
|---|---|
| INPUT | Module 24's one door |
| UNDERSTAND | classification, Module 22 |
| RECALL | `context.py` |
| **PLAN** | **exists, unreachable from a conversation** |
| SELECT MODEL | Module 22 |
| SELECT TOOL | `context.select_tools`, Module 14 |
| EXECUTE | `agent.py`, READ only |
| OBSERVE | `Recorder`, Module 20 |
| EVALUATE | nothing per-turn |
| UPDATE MEMORY | nightly, not in the loop |
| RESPOND | the chat route |

One stage is missing a connection, and two do not exist. This module builds the
connection and declines the other two, for reasons below.

## The autonomy decision, recorded

`phase-3.md` warns that the questions `docs/planner.md` and `docs/tools.md` leave
open *"get answered deliberately, or by accident"* here. Answered deliberately,
by the owner, on 2026-09-05:

**The current trade stands. No new autonomy.** The loop plans and executes READ
work; every write still stops for a person, batched through the run machinery
that already exists. Nothing in this module widens what Kai may do unattended.

The reason to record rather than assume it: `docs/tools.md` states that tools run
as the backend's user with its full privileges and that *"confinement is by
convention in code, not by the operating system."* Widening execution before
that changes would make a prompt-injection failure into a real write, and this
codebase already treats tool output as untrusted for exactly that reason.

## What this module builds

**A way for Kai to notice it has been handed a plan, and to say so.**

1. A `propose_plan` tool. The model asks for it the way it asks for any tool,
   which means the decision costs no extra inference on the ordinary path — a
   turn that is not plan-shaped never pays for asking whether it is.
2. It **drafts and stores a plan, and starts nothing.** A plan is inert: rows in
   a table, no run, no step, no execution. Creating one changes nothing in the
   world, which is what makes this a proposal rather than an action.
3. The reply carries the proposal, so a client can show the steps and offer to
   start it. Confirming is `POST /runs` with the plan — the endpoint that
   already exists, doing what it already does.

That is the whole of it. The person still decides, and the thing they decide is
the same thing they could always have decided; what changes is that they are now
asked.

### The limit, stated rather than discovered

`propose_plan` is a tool, so it needs `use_tools: true`. A chat request with
tools off cannot propose a plan.

Making it work without tools means detecting plan-shape on every message, which
is either a regex over English or a second model call on the latency path.
Module 12 refuses the second on the record, and the first would misfire on every
question containing the word "first". Requiring the flag is worse for discovery
and better than both, and a client that wants proposals sets it.

## What this module declines, and why

**EVALUATE.** A per-turn judgement of whether the answer was any good costs a
second model call on the latency path — the exact thing `kai/router/__init__.py`
refuses in as many words — and asks a model to mark its own work. Module 20
already evaluates, on a schedule, against fixed checks that can actually fail.
An honest per-turn evaluation needs a signal Kai does not have; the one it could
fabricate would be worse than none, because it would look like data.

**UPDATE MEMORY in the loop.** Module 5 distils conversations nightly, and
`nightly.py` does it when the conversation is *settled* — which is the point.
Memories written mid-conversation are written before anybody knows how the
conversation ends. Moving it into the turn adds latency to every reply to
produce worse memories.

Both are listed in `phase-3.md`, so declining them is a decision that has to be
written down rather than a step quietly skipped. If either is wanted later, it
should arrive as its own module with its own argument.

## Requirements

- A `propose_plan` tool, `READ` permission, that drafts steps and stores a plan
  without starting anything.
- Drafting goes through Module 24's door as `REASONING`, like every other draft.
- The proposal reaches the chat response as structured data - plan id, goal,
  steps - not only as prose the model repeated.
- The tool is registered like the others, in the same registry, meeting the same
  permission gate and the same audit log. No second front door.
- A proposal creates no run, no step, and executes nothing. Asserted by a test.
- `docs/planner.md` and `docs/tools.md` corrected where they describe a system
  that no longer exists.
- No change to the write policy, the confirmation tokens, or the READ-only rule.

## Non-goals

- **No new autonomy.** Decided above. A write still stops for a person.
- **No auto-starting runs.** Kai proposes; a person starts. The difference is
  the module.
- **No evaluation stage, no in-loop memory.** Declined above, with reasons.
- **No changes to the planner or the orchestrator.** Both work. This gives them
  a way in from a conversation, and touches neither.

## Tests

- A model asking for `propose_plan` gets a stored plan back, and no run exists
  afterwards.
- The proposal appears on the chat response as structured data.
- Drafting asks for `REASONING`.
- The tool is `READ`, so the loop runs it without a confirmation - and a test
  says why that is safe: it starts nothing.
- Starting the proposed plan is the ordinary `POST /runs` path, unchanged.
- With `use_tools` false, chat behaves exactly as it did before this module.
