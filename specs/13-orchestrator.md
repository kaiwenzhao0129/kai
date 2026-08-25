# Module 13 — Agent Orchestrator

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 1, 6 and 7. Requires the tool system to
be enabled, which requires backend authentication to be configured
(`docs/tools.md`).

---

You are building Kai's agent orchestrator.

Modules 1-10 produced an assistant that answers. This module produces one that
*does something and comes back*. Until now a request became one model call and a
reply; now it becomes a plan with steps, each of which may use tools, and which
survives being interrupted.

## What already exists and must not be rebuilt

- **`backend/agent.py`** — a single-turn loop: the model proposes tools, only
  READ tools run, the loop is capped and detects repeats. This is the reasoning
  step, not the orchestrator. Call it; do not replace it.
- **`planner/`** — plans, ordered steps, per-step status, `next_step`. This is
  what a task *is*. The orchestrator advances it; it does not invent its own.
- **`tools/manager.py`** — the permission gate and the confirmation token.

The orchestrator is the loop *around* those three. It owns none of their jobs.

## The shape

```
goal
 ↓
plan          (planner drafts steps; the model only supplies wording)
 ↓
for each step:
   reason  →  READ tools  →  observe        (agent.py, unchanged)
   any write the model asks for is RECORDED, not run
 ↓
one batch of proposed writes, shown in full
 ↓
human approves some, all, or none
 ↓
approved writes execute
 ↓
verify → report
```

## The rule that does not bend

**A model may name a tool. It can never approve one.** Batching changes *when*
the human is asked and *how many times* — once per run instead of once per
write. It must not change *whether* they are asked, and it must not introduce a
new way to grant permission.

Build the batch out of the confirmation tokens `ToolManager` already issues. Each
one stays bound to its specific tool and arguments, stays single-use, and stays
subject to its own expiry. A batch is N tokens held together for review, and
nothing more. If you find yourself adding a flag that bypasses
`_require_confirmation`, stop — that is the failure this design exists to avoid.

## Requirements

- Start a task from a goal.
- Maintain task state across process restarts.
- Execute steps, calling the existing agent loop per step.
- Collect proposed writes into one reviewable batch instead of running them.
- Resume after approval; apply only what was approved.
- Stop conditions: done, blocked, cancelled, step budget exhausted.
- Cancel a run in progress.
- Record what actually happened per step, so a finished run can be read back.

## Deliberate non-goals for this module

- No scheduling. "When should this run" is Module 17.
- No model routing. Every call goes to the one brain. That is Module 12.
- No retry policy beyond reporting a failed step as blocked. Retries need a
  failure taxonomy that does not exist yet.

## After completion

- Explain what the orchestrator owns that the planner and the agent loop do not.
- State honestly what a run cannot yet recover from.
