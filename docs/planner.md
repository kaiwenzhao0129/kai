# Planner

Turns a goal into structured, trackable steps.

## How planning differs from chatting

| | chat | plan |
|---|---|---|
| lifetime | one exchange | until finished or abandoned |
| state | none | every step has one |
| resumable | no | `next_step` answers "where was I" |
| audit | the transcript | what was done, skipped, blocked, and why |

*"Prepare for my UCSD move"* is not a question with an answer. It is a thing
with a middle, which someone has to still be holding a week later. That is the
distinction the module exists for — everything else follows from it.

## The model drafts; the planner decides

```python
planner.draft(goal, drafter=lambda g: brain.ask(DRAFT_PROMPT + g))
```

Same shape as memory's summariser. The planner owns what a plan **is** — ordered
steps, each with persistent state, a limit of 20 — and never decides what the
steps should say. The backend wires the brain in; neither module imports the
other.

`POST /plans` with `steps` creates a plan directly. Without them, the model
drafts it.

## Parsing model prose

Models rarely return a clean list. They add preamble ("Here is a plan:"), a
sign-off ("Good luck!"), and blank lines. Rather than demand JSON and fail when
it is malformed, `parse_steps` prefers lines explicitly marked as list items and
ignores the rest:

```
Here is a plan:          -> dropped (trailing colon)
1. Check housing         -> kept
2. Make a checklist      -> kept
- Set reminders          -> kept
Good luck!               -> dropped (unmarked, and marked lines exist)
```

Only if **nothing** is marked — a model that answered with a bare list — is
every non-empty line taken instead. A drafter that produces nothing usable is
an error, not an empty plan: an empty plan looks like progress.

## Step states

| Status | Meaning | Counts as progress |
|---|---|---|
| `pending` | not started | no |
| `done` | finished | yes |
| `skipped` | deliberately not doing it | yes |
| `blocked` | cannot proceed yet | **no** |

`blocked` is separate from `pending` because "I have not started" and "I cannot
start" are different, and only one of them is your fault. It still counts as
outstanding work, so a blocked plan never looks finished.

Finishing the last step **finishes the plan** without a second call — making
someone close it by hand is how a system fills with plans that are actually
done. Adding a step to a finished plan reopens it, because plans change as you
learn what they involve.

Abandoned plans are **kept**, not deleted. Knowing a goal was dropped is
information.

## Storage

Plans live in the memory database file, in their own tables. Kai's state stays
**one file**, so backing it up remains a single `cp` — the property
`docs/memory.md` argues for. The tables are the planner's own; memory does not
know they exist.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/plans` | create, with or without steps |
| `GET` | `/plans` | list (active by default) |
| `GET` | `/plans/{id}` | one plan |
| `PATCH` | `/plans/{id}` | change status |
| `POST` | `/plans/{id}/steps` | append a step |
| `PATCH` | `/plans/steps/{id}` | advance a step |

## Toward autonomy — where it got to

This section used to say plan execution "deliberately is not wired up", and that
making it work needed *scoped approval, a real audit trail, and a way to stop a
plan mid-flight*. **All three were built, and it is wired up.** Corrected
2026-09-05, because a standing brief that says a subsystem is missing when it is
running is worse than no brief.

| What was needed | Where it is |
|---|---|
| scoped approval | `Runs.queue` / `approve`, `ProposalState` (Module 13) |
| a real audit trail | `governance.audit_log`, append-only (Module 19) |
| a way to stop mid-flight | `Governor.stop()`, `EmergencyStopError` (Module 19) |

`POST /runs` starts and advances a run; `backend/actions.py` lets a scheduled
task work an entire plan on its own. A run works its plan to the end in one
pass, **collecting every write and executing none of them**, then stops and
shows the batch. That is what answers the twelve-step objection: fourteen
deletions cost one decision rather than fourteen.

**What has not changed is the trade.** The agent loop runs READ tools only, and
every change still waits for a person. Re-affirmed deliberately by the owner on
2026-09-05 as part of Module 25 rather than drifting: `docs/tools.md` records
that tools run as the backend's user with no operating-system confinement, so
widening execution before that changes would turn a prompt-injection failure
into a real write.

Since Module 25 a conversation can reach all of this. `propose_plan` lets Kai
draft a plan for a request that has a middle and **start none of it**; the
person starts it through the same `POST /runs`.

## Known gaps

- **No dependencies between steps.** Steps are ordered, not a graph.
- **No dates or reminders.** The spec mentions deadlines; there is no
  scheduling here, and nothing fires.
- **No link to memory.** A finished plan does not become a `decision` or
  `project` memory automatically, though both kinds exist for it.
- ~~**Nothing executes anything**~~ — resolved; see above. What remains
  deliberate is that nothing *writes* anything without a person.
