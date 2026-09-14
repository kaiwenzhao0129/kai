# Module 33 — Personality as Structured State

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Module 9 (personality) and the mood layer added
alongside it. Needs no new infrastructure, no new dependency, and no migration —
the file it reads is the file it already read.

---

## The problem this module exists for

`specs/phase-4.md` puts this second in the priority order and calls it *"the
immediate major development target"*. The argument there is short:

> Personality today is a rendered string plus a mood. That works and it is not
> enough.

The document asks for four things to be kept apart — **identity**, **core
personality**, **behavioural preferences**, and **dynamic state** — because
*"keeping them apart is what makes the rest of this plan buildable"*. That is a
claim about buildability, so the test of this module is not whether the four
names appear anywhere. It is whether anything downstream can now be built that
could not be built before.

Two things can:

1. **The growth ladder** (`phase-4.md` §4) needs *repeated evidence* to move a
   trait gradually. A trait was a string. A string is present or absent, and
   has nowhere to put "seen four times". It is now a name and a **strength**.
2. **The promotion rule** needs to know which fields growth may touch and which
   it may not. `LAYER_OF` and `CHANGED_BY` say so, in code, and over HTTP.

## What was actually there

| layer | before | after |
|---|---|---|
| identity | `name`, `role` | + `purpose`, `values`, `relationship` |
| core personality | `traits: tuple[str, ...]` | `tuple[Trait, ...]`, each with a strength |
| behavioural preferences | `formality`, `humour`, `verbosity` | + `proactivity`, `challenge` |
| dynamic state | `Mood` | unchanged, and deliberately so |

Dynamic state needed nothing. It was built the week before and it was built
right: not persisted, expiring after thirty minutes, riding in the context
block rather than the system prompt. This module leaves it alone and makes it
*visible* — `GET /personality` shows all four layers, and the fourth is the one
with no field on the profile.

## Why the layers are a map and not a nesting

`Profile` stays flat. `LAYER_OF` says which layer each field belongs to.

Nesting would have read better and would have broken
`personality.profile.name` — five call sites and a self-check, on a system that
is running and answering. The layering has exactly two jobs: decide render
order, and decide what may change a field. Both work on a map.

There is a test asserting `set(LAYER_OF) == set(Profile.field_names())`, so a
field added without a layer is a failure rather than a field that quietly
belongs to nothing.

## Traits have a strength, and that is the whole module

```
STRONG   0.8   rendered as "very blunt"
PRESENT  0.7   rendered as "blunt"  — and the default, so nothing changed
FAINT    0.45  below this it is stored, served, and does not reach the model
```

`PRESENT` is 0.7 for one reason: a `traits = ["blunt"]` written before
strengths existed must render the prompt it rendered then. It does, and a test
asserts the two prompts are equal rather than merely similar.

**A faint trait is kept.** This is the same bargain `confirmed_at` makes for
preferences, for the same reason: something Kai has noticed once is not yet part
of who Kai is, and rendering it as though it were is how a single conversation
redefines a character. The strength is stored so it can climb.

Traits render in the order they were written, not sorted by strength. Sorting
would rewrite the sentence every time a number moved, which is a strange thing
for a character to do.

## Two fields that change what Kai does

`formality`, `humour` and `verbosity` change how Kai *sounds*. These two change
what it *does*, which is what `phase-4.md` §3 asks for — personality that acts
rather than personality that is described.

**`proactivity`** — `quiet` | `responsive` | `forthcoming`. Whether Kai
volunteers anything nobody asked for.

**`challenge`** — `defer` | `candid` | `insistent`. The plan names this one
directly: *"when it should challenge Kaiwen, and when it should be quiet"*.

Both default to the middle value, worded to describe what Kai already did, so
turning this on is not a behaviour change nobody asked for. They add two lines
to the system prompt.

## The file gains a table, and it has to be last

```toml
name = "Kai"
purpose = "…"
values = ["honesty", "usefulness"]
relationship = "…"

proactivity = "responsive"
challenge = "candid"

[traits]
"direct" = 0.7
"candid about uncertainty" = 0.7
```

A TOML table ends the top-level section, so a scalar written after `[traits]`
comes back as a trait called `formality` — which parses happily and is wrong.
`save()` writes the table last and `test_the_traits_table_is_written_last`
asserts the file layout rather than only the round trip.

`parse()` accepts three shapes for `traits`: the mapping the file now writes,
the list of strings every caller wrote before, and `Trait` objects. So an
older `personality.toml` loads, and a client written against v1.0.0 can still
`PUT` its body.

## What a caller can see

This is the part the module is judged on, because this repository has now found
**nine** instances of *built, tested, documented, and wired to fewer places than
the claim implied* — the most recent being `confirmed_at`, which gated every
reply and did not cross the API.

So `GET /personality` returns, beside the profile and the rendered prompt:

- `layers` — the fields grouped as identity / character / conduct / **dynamic**,
  the last holding the live mood that is on no profile.
- `changed_by` — who may change each layer. The contract the growth ladder will
  be written against, served alongside the thing it constrains.
- `acting_traits` — the traits actually rendered, *as* rendered. The difference
  between a trait that is kept and a trait that acts is invisible from `traits`
  alone, and invisible differences are this project's characteristic bug.

## The self-check

`_personality_reaches_the_model` checked the name. It now checks every set
layer: name, purpose, relationship, each value, and each acting trait.

A check on one field would have passed while two thirds of who Kai is went
missing, because each layer is rendered by its own branch and a branch that
stops firing leaves the others working. Two tests: one that the check fails on
a prompt missing a layer, one that it passes on a whole personality without
crying wolf about the faint trait that is absent on purpose.

## What this module does not do

- **It does not promote anything.** `CHANGED_BY` states who may change each
  layer; nothing yet exercises it. That is `phase-4.md` §4, and it needs
  repeated evidence and a confidence score, neither of which exists.
- **It does not read personality back from the device.** Same line `mood.py`
  draws: the brain decides what, the companion decides how it is expressed.
- **It does not touch the context block.** Every layer added here is stable, so
  all of it belongs in `message[0]` where the KV cache keeps it free.
