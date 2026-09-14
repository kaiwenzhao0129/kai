# Module 34 — Personality Growth

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Module 5 (memory), Module 9 (personality), the
`confirmed_at` rung, and Module 33 — a trait needs a strength before there is
anywhere for evidence to land. All built.

---

## The problem this module exists for

`specs/phase-4.md` §4 draws a ladder and says which rungs exist:

```
Observation          distillation proposes                      ✓ built
Candidate                                                       ✓ built
Repeated evidence                                               ✗
Confidence increases                                            ✗
Proposed change                                                 ✗
Kaiwen confirms      confirmed_at, per-memory, no bulk agree    ✓ built
Learned personality                                             ✗
```

The missing rungs are the middle. And the thing to notice is that the middle
rung's raw material was **already being produced and thrown away**: `store()`
recognises a memory it already holds, calls `touch_memory`, and forgets that it
happened again.

So this is not new machinery. It is a count of something that was happening
anyway.

## Distinct sources, not occasions, and why that is the whole design

`Memory.distil` says of itself:

> Idempotent **in practice** rather than by design: `store()` collapses
> identical content, so distilling the same conversation twice is harmless when
> the model phrases things the same way and produces **near-duplicates when it
> does not**.

A naive counter would therefore let **one conversation** reach the promotion
threshold on its own — distil, rephrase, distil again. `phase-4.md` forbids
exactly that: *"no single conversation may permanently redefine Kai."*

So evidence is a table, not an integer:

```sql
CREATE TABLE memory_evidence (
    memory_id INTEGER NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
    source    TEXT    NOT NULL,
    first_at  TEXT    NOT NULL,
    PRIMARY KEY (memory_id, source)
) WITHOUT ROWID;
```

The primary key enforces the property instead of a caller remembering to. One
conversation is worth one piece of evidence however many times it is distilled.

A memory stored with no source collapses to one row under `unknown`. An
unattributed repeat cannot be *shown* to be independent, and this number decides
what becomes permanent, so it is not counted as though it were.

## The count is a cache that cannot drift

`memories.evidence` exists so every read is cheap. It is **recomputed** from
`memory_evidence` on each write rather than incremented, so there is no
arithmetic to get wrong — and `evidence-consistent` checks it anyway, because
the number gates what becomes permanent and nothing about a wrong integer looks
wrong. A test corrupts the column by hand and asserts the check fails.

## There is no confidence score

§4 says *"confidence increases"*. It does — `evidence` is the number, and a
separate float would be a monotone function of an integer, which is two numbers
saying one thing. The threshold is also easier to argue with when it reads as a
count of conversations.

`EVIDENCE_TO_PROMOTE = 3`, stated rather than measured because there is nothing
here to measure yet. One is the observation itself and says nothing; two is a
coincidence, and is what a single re-run of distillation could reach if sources
were not counted; three is the smallest number that means *this keeps
happening*.

## Two gates, in series

```
confirmed_at   →  this preference may shape replies
candidate      →  this preference may become part of who Kai is
```

Both must be open. A preference not trusted with one reply is not trusted with
every reply, however often it has been noticed — so `candidates()` asks for
confirmation *and* evidence, and the promotion endpoint re-checks both rather
than trusting whoever called it.

A **fact** is never a candidate. Being reminded of a recollection often does not
make it part of a character.

## The adjective comes from a person

A preference is a sentence — *"prefers concise technical explanations"*. A trait
is an adjective — *"concise"*. Going from one to the other is a judgement, not a
transformation.

`memory` may not contain AI reasoning and `personality` may not import memory,
so there is nowhere for that judgement to live in code even if it should. It is
asked for: `POST /personality/traits` takes `{memory_id, trait, strength}`.

That is deliberate rather than a limitation. The one piece of judgement in the
ladder is the one a person keeps.

## What the endpoint refuses

Three conditions, each a sentence from `phase-4.md` turned into a status code:

| refused | because |
|---|---|
| not a preference | a fact is a recollection, not a character |
| not confirmed | it does not shape a single reply yet |
| fewer than 3 distinct sources | *no single conversation may permanently redefine Kai* |

Promoting the same preference twice **replaces** the trait rather than
appending, so a second promotion raises a strength instead of rendering *"You
are concise, concise."*

`PUT /personality` still writes any trait by hand, and that is not an
inconsistency to be tidied away later: this gate exists to stop **Kai** changing
itself off the back of one conversation, not to lock a person out of their own
personality file.

## Announced, because the rung below it was not

`_noticed` exists in the console because the confirmation gate was built and
*nothing announced it* — inferred preferences sat inert and invisible. A
promotion nobody is told about is the same failure one rung up, and quieter: a
candidate that is never promoted looks exactly like having no candidates.

So the console gets a section, bound by the same rule the noticed section is
bound by — **the count is status and may ride on the diary cookie; the sentence
is a memory and needs the real token.** It shows the sources, not just the
count, because a number a person is asked to act on should be checkable.

`MemoryRecord.evidence` crosses the API for the same reason `confirmed_at`
eventually had to: a caller that cannot read it cannot tell a candidate from a
passing remark.

## What this module does not do

- **Nothing promotes itself.** The endpoint is the only door and a person walks
  through it. `CHANGED_BY` said character changes by *"a preference confirmed
  often enough to be promoted"*; this is that sentence built, and the promoting
  is still a person's.
- **No trait strength moves on its own.** Further evidence on a promoted
  preference does not raise the trait. Drift with no decision in it is the
  thing §4's ladder is shaped to avoid, and there is no argument yet for which
  direction it should drift.
- **No provenance in the profile.** `personality.toml` records that Kai is
  concise, not which memory made it so. Worth having — *"why am I like this?"*
  is a real phase-4 question — and it needs a nested TOML shape that the file
  does not have yet.
