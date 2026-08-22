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

## Toward autonomy — and why it stops here

The obvious next step is letting Kai *execute* a plan: take `next_step`, pick a
tool, run it, mark it done, repeat. Everything needed already exists — the
planner tracks state, the tool manager gates actions, the agent loop runs tools.

**It deliberately is not wired up.** A plan executor is an agent taking many
actions without a human between them, and the current confirmation model puts a
person in front of every change. That is the right trade today, but it does not
survive contact with a twelve-step plan — nobody confirms twelve times.

Making that work needs a different design, not more code: scoped approval
("these tools, this plan, until it finishes"), a real audit trail, and a way to
stop a plan mid-flight. Worth doing deliberately rather than by extension.

## Known gaps

- **No dependencies between steps.** Steps are ordered, not a graph.
- **No dates or reminders.** The spec mentions deadlines; there is no
  scheduling here, and nothing fires.
- **No link to memory.** A finished plan does not become a `decision` or
  `project` memory automatically, though both kinds exist for it.
- **Nothing executes anything** (above).
