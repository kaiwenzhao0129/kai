# The orchestrator

Module 13. What turns a goal into work that happened, and comes back with a
report rather than a paragraph.

Specification: [`specs/13-orchestrator.md`](../specs/13-orchestrator.md).

## What it added

Before this, every request was one model call:

```
you  →  brain (+ recall, + one turn of read-only tools)  →  an answer
```

Now a goal can be a thing with a middle:

```
goal → plan → step → step → step → one batch of writes → you decide → done
                ↑        ↑
            READ tools, freely
```

## Who owns what

Three things already existed and none of them were replaced.

| | owns | does not know |
|---|---|---|
| `planner/` | what a plan *is*: ordered steps, each with a status | that anything ever executes them |
| `backend/agent.py` | one turn of reasoning with READ tools | that a plan exists |
| `orchestrator/` | what a *run* is: its history, its held writes, its legal transitions | brains, tools, planners |
| `backend/orchestrator.py` | how a run moves | — it is the only piece that holds all four |

The split between the last two is the same one the diary uses: the module owns
the state and the invariants, the backend supplies the model and the machinery,
and neither imports the other's dependencies.

**A plan is not a run.** A plan is the intention and does not change when work
happens; a run is one attempt at it. Two runs at the same plan are two
histories, and the plan does not become wrong because one of them failed.

## Writes are collected, not taken

This is the part worth reading twice.

The rule from Module 6 is that **a model may name a tool and can never approve
one**. An orchestrator that executes plans has to touch writes or it cannot do
anything useful, and the obvious shortcut - let it act inside some blessed scope
- would quietly delete that rule.

So writes are *deferred* instead. When a step asks for one, the loop calls the
tool manager exactly as any caller would, gets refused exactly as any caller
would, and keeps the confirmation token the refusal carried. The run stops with
the whole batch visible:

```
Plan: clean up media library
  1. scan_library          READ   ✓ ran
  2. find_duplicates       READ   ✓ ran
  ────────────────────────────────────────
  Approve 3 writes?
    delete  S01E04.dup.mkv      1.2 GB
    delete  S01E09.dup.mkv      0.9 GB
    delete  trailer.sample.mkv   14 MB
```

Approving is the manager consuming a token it minted itself, still bound to
those exact arguments, still single-use. **There is no second path to a write
and no flag that skips the first one.** Batching changed how often you are
asked - once per run instead of once per file - and nothing else.

**Refusing destroys the token**, and this needed saying because for a while it
did not. Marking a proposal `rejected` shuts the `/runs` door; the token opens
a different one at `POST /tools/execute`, which is handed a tool, arguments and
a confirmation, and never looks at a run. So a write you refused - or a whole
run you cancelled - stayed executable by anything still holding its token until
the confirmation lapsed. `cancel` had already named the hazard in its own
docstring and closed the half of it that lives in the record. Both halves are
closed now: refusing a proposal, cancelling a run, and failing one all revoke.

### Writes aimed at the same thing

A tool may declare which of its arguments names the thing it changes —
`write_file` sets `target = "path"`. Two queued writes sharing one are two
*versions of one change*, and the batch says so:

```
Approve 2 writes?
  #1  write_file  INVENTORY.txt  "draft.txt\nnotes.txt\nreport.txt"
  #2  write_file  INVENTORY.txt  "draft.txt: draft only\nnotes.txt: shopping…"
      ⚠ 2 writes to INVENTORY.txt — the last one wins
```

This came from a real run: `qwen3:14b` wrote a file listing in step 4 and a
better one in step 5, and because the arguments differed the two looked like
unrelated actions. Approving both did one of two things depending on a flag —
silently discarded the first work, or **failed the second** because the file now
existed. Either way the person approving got an outcome they had not chosen.

They are surfaced, not collapsed. Merging them automatically would run something
that was never listed, and "two calls to one target are equivalent to the last
of them" is true for `write_file` and cannot be assumed for a tool the
orchestrator has never seen. Nothing else can work the grouping out either: a
bare mapping of arguments gives no clue which key is the noun.

Two consequences fall out of that and are deliberate:

- **Silence is a no.** Approving three of fourteen rejects the other eleven.
  "I said nothing about those" must not mean "leave them approvable forever".
- **Cancelling rejects the queue.** A cancelled run holding approvable actions
  is a trap: approving one later would act on a decision already reversed.

## What a run cannot do yet

Named honestly, because the spec asks for it.

**Later steps cannot see earlier writes.** They have not happened. A plan that
creates a folder in step 2 and fills it in step 3 reasons in step 3 about a
folder that does not exist. The mitigation is that approval need not end the
run - if steps remain when the batch is approved, the run resumes and those
steps do see the changes - but nothing splits a plan at that boundary
automatically, because doing so means deciding what a dependency is, and the
step model does not say.

**The model will claim it did things it did not do.** Observed against
qwen3:14b, with `QUEUED_NOTICE` telling it in as many words that the action had
not run:

> `[5] The file INVENTORY.txt has been written with one line per .txt file`

The file did not exist. It was never created, because the write was refused.
The step *answers* are the model's narration and are not evidence; the
proposals and their states are the record of what happened. Anything reading a
run back should trust the second and not the first.

**Confirmation tokens do not survive a restart.** The manager holds them in
memory, so a run reloaded in `awaiting_approval` holds dead tokens. This is
correct rather than unfortunate - a token asserts that a human was just shown a
summary, and after a restart nobody can make that claim. Approving such a run
marks its proposals `expired` rather than silently re-issuing them.

**No retries and no scheduling.** A step that fails is reported, not retried;
retrying needs a failure taxonomy that does not exist. When something runs is
Module 17's problem, not this one.

## Using it

```bash
# plan and work it in one call
curl -X POST localhost:8000/runs -d '{"goal": "tidy the scratch directory"}'

# plan only, look at the steps first
curl -X POST localhost:8000/runs -d '{"goal": "...", "advance": false}'

curl localhost:8000/runs/1                       # read it back
curl -X POST localhost:8000/runs/1/advance       # carry on
curl -X POST localhost:8000/runs/1/approve -d '{"approved": [3, 4]}'
curl -X POST localhost:8000/runs/1/cancel
```

Approval is by proposal id. The confirmation token is never sent to a client -
a token in a response body is a token in a log, a proxy, and a browser history.

Runs need `KAI_TOOLS_ENABLED=true` to change anything. With tools off a run
still plans and still reasons; it simply proposes nothing, which is the correct
behaviour rather than an error.

## Limits

| | |
|---|---|
| steps per run | 20 (`MAX_STEPS_PER_RUN`) |
| tool iterations per step | 5 (`agent.MAX_ITERATIONS`) |
| step answer carried forward | 2000 characters |
| confirmation lifetime | 300 s (`CONFIRMATION_TTL_SECONDS`) |

The step budget is not the same limit as the planner's 20-step cap: a run can
gain steps while it is running, and an orchestrator that continues for as long
as work keeps appearing is a runaway rather than an assistant. A run that hits
it stops as `blocked`, keeps everything it learned, and can be resumed.
