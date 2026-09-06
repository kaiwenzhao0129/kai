# Module 26 — Persistent User Experience

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Module 25, which is built. It closes a gap that
Module 25 opened, so it has to come after it.

---

## Most of this module already exists

[`phase-3.md`](phase-3.md) lists seven things for Module 26. Six are built, and
saying so is the first job — a spec that proposes building them again would
produce a second personality system and a second notion of presence.

| What the roadmap asks for | Where it is |
|---|---|
| personality | Module 9, `kai/personality/`, editable at runtime via `PUT /personality` |
| interaction style | `Profile.formality`, `humour`, `verbosity` |
| conversation continuity | `conversation_id`, `memory.history()`, Module 5 |
| presence | `Device` — activity, emotion, gaze, revision counter |
| user-facing state | the above, plus the mood marker on a reply |
| preferences | a memory `kind`, recalled by relevance |
| **long-running relationships between conversations and tasks** | **nowhere** |

The last row is the module.

## The gap, demonstrated

Nothing in `kai/planner/`, `kai/orchestrator/` or `kai/tasks/` refers to a
conversation. There is no column, so there is nothing to filter on, and
`ContextBuilder.working()` — the thing that tells the model *"what you are in
the middle of"* — takes no conversation argument at all.

The consequence is not subtle. Two plans, two conversations, and this is what
**every** conversation is told:

```
- plan #2 (plan Sam's birthday) is at 0/1, next: book restaurant
- plan #1 (prepare for the UCSD move) is at 0/2, next: book movers
```

Ask about the birthday and Kai is reminded, in the same breath, that it owes you
a moving plan. `working()` was added so that a run waiting for approval was not
invisible to the model — which was right, and it reached for *every* piece of
unfinished work because there was no way to ask for the relevant one.

## Module 25 made this worse, which is why it is next

`propose_plan` drafts a plan **from a conversation** and drops the association
in the same breath. Draft a plan on Tuesday, come back on Thursday, and the
conversation and the plan are two unrelated objects with no way to get from
either to the other. The feature that makes plans easy to create is the feature
that makes their disconnection obvious.

This is the honest reason it is a module rather than a footnote: one long-lived
thread of work is what `docs/planner.md` calls *"a thing with a middle"*, and a
middle nobody can find their way back to is not much of one.

## What this module builds

**A plan knows which conversation it came from, and a conversation is told about
its own work first.**

1. A nullable `conversation_id` on a plan. Nullable because most plans have no
   conversation and never will.
2. `propose_plan` records the conversation it was asked in.
3. `ContextBuilder.working()` takes a conversation and prefers its work.

### The rule that makes this safe

**Work with no conversation is still shown.** A plan created through
`POST /plans`, or by a scheduled task at three in the morning, belongs to no
conversation. Filtering strictly would make Kai forget things it is genuinely in
the middle of — a worse failure than the one being fixed, and a silent one.

So the rule is: *this conversation's work, plus work that belongs to no
conversation.* Another conversation's work is the only thing withheld, and it is
the only thing that was never relevant.

## What this module declines

**A preferences store.** The roadmap lists preferences, and Kai has them: a
memory of `kind="preference"`, retrieved by relevance alongside everything else
it knows about you. A second home for the same fact would mean two places to
write it, two to read it, and a question — *which one wins* — that nothing in
the codebase currently has to answer. Module 5 owns what Kai knows about the
user, and preferences are that.

If a first-class preferences surface is wanted later, the argument to make is
about *editing* — that a person should be able to see and change a preference
without going through memory search — and that is a UI module, not a storage one.

**Anything to do with personality, presence or interaction style.** All built.
Touching them here would be a rewrite in search of a reason.

## Requirements

- A nullable `conversation_id` on a plan, migrated onto existing databases the
  way `audit_log.trace` was — detect the missing column, `ALTER TABLE`, log it.
- `propose_plan` records the conversation it was asked in, when there is one.
- `ContextBuilder.working()` accepts a conversation and returns that
  conversation's work plus unattached work, never another conversation's.
- The chat path passes its `conversation_id` through, so this happens on the
  path that actually has one.
- A conversation with no id — the client-supplies-history case — behaves as it
  does today and sees unattached work.
- Nothing about runs, steps, approval or execution changes.

## Non-goals

- **No preferences store**, no personality change, no presence change. Declined
  above.
- **No conversation link on runs or tasks.** A run belongs to a plan and the
  plan carries the association; a second copy on the run would be a second thing
  to keep true. A scheduled task has no conversation by definition.
- **No cross-conversation search.** "Which conversation was that plan from" is a
  question this module makes answerable; answering it in a user interface is not
  this module.

## Tests

- A plan proposed in a conversation records that conversation.
- `working()` for one conversation shows its plan and not another's.
- A plan with no conversation is shown to every conversation.
- A request with no `conversation_id` still sees unattached work.
- An existing database without the column gains it, and old plans read back with
  `conversation_id` of `None`.
- `POST /plans` still works and still produces an unattached plan.
