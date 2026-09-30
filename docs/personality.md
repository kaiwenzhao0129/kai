# Personality

How Kai communicates, kept out of code.

The profile lives at `{data_dir}/personality.toml`. Changing how Kai sounds is
editing a text file — not a code change and a redeploy.

```toml
# Kai's personality. Edit freely; it is read at startup.

# Identity — who Kai is. Changed by a person editing it.
name = "Kai"
role = "a local-first personal assistant"
purpose = ""                 # what Kai is for, in one sentence
values = []                  # what Kai holds to when the answer is not obvious
relationship = ""            # who Kai is to the person it is talking to

# Conduct — how Kai behaves. Changed freely.
formality = "neutral"        # casual | neutral | formal
humour = "dry"               # none | dry | playful
verbosity = "balanced"       # terse | balanced | detailed
proactivity = "responsive"   # quiet | responsive | forthcoming
challenge = "candid"         # defer | candid | insistent
languages = []               # empty = mirror whatever the user writes
custom_instructions = ""

# Character — adjectives and how much of each, 0.0 to 1.0.
[traits]
"direct" = 0.7
"candid about uncertainty" = 0.7
```

`traits` are **adjectives** — they render as "You are X, Y.", so a verb phrase
there produces broken English.

The `[traits]` table is written **last**, and has to be: a TOML table ends the
top-level section, so a scalar after it comes back as a trait called
`formality`, which parses happily and is wrong.

## Traits have a strength

```
0.8 and up   rendered as "very blunt"
0.7          rendered as "blunt" — the default, so nothing changed
below 0.45   stored, served, and does not reach the model
```

A trait used to be a string, and a string can only be present or absent. The
growth ladder in `specs/phase-4.md` §4 needs *repeated evidence* to move
something gradually, and there was nowhere to put it.

**Below the faint threshold a trait is kept, not dropped.** Same bargain
`confirmed_at` makes for preferences, and for the same reason: something Kai
noticed once is not yet part of who Kai is, and rendering it as though it were
is how a single conversation redefines a character. The strength stays so it
can climb.

The default is 0.7 for one reason — a `traits = ["blunt"]` written before
strengths existed must render the prompt it rendered then. A test asserts the
two prompts are *equal*, not similar.

Traits render in the order they were written. Sorting by strength would rewrite
the sentence every time a number moved.

## Where a trait comes from

A trait can be written by hand. It can also be **grown**, and that path has
gates on it — `specs/phase-4.md` §4, built as
[Module 34](../specs/34-personality-growth.md):

```
Kai notices a preference          distillation, from a transcript
    ↓                             stored unconfirmed; shapes nothing
You agree to it                   confirmed_at — now it shapes replies
    ↓
It keeps coming up                three *distinct* conversations
    ↓                             /memory/candidates
You give it a word                POST /personality/traits
    ↓
It is part of who Kai is          a trait in personality.toml
```

**Two gates in series.** A preference not trusted with one reply is not trusted
with every reply, however often it has been noticed.

**The adjective is yours.** A preference is a sentence and a trait is an
adjective; going from one to the other is a judgement, and it is the one piece
of judgement in the whole ladder that a person keeps.

**Three distinct sources**, counted by conversation and not by occasion —
because distilling one conversation twice produces near-duplicates, and a
naive count would let a single conversation put a trait into who Kai is. That
is the one thing `phase-4.md` says must never happen.

`PUT /personality` still writes any trait directly. That is not an
inconsistency: the gate stops *Kai* changing itself off one conversation, not
you editing your own assistant.

## Two fields that change what Kai does

`formality`, `humour` and `verbosity` change how Kai **sounds**.

| field | values | what it decides |
|---|---|---|
| `proactivity` | `quiet` · `responsive` · `forthcoming` | whether Kai volunteers anything nobody asked for |
| `challenge` | `defer` · `candid` · `insistent` | when Kai pushes back, and when it lets something go |

`specs/phase-4.md` names the second one directly — *"when it should challenge
Kaiwen, and when it should be quiet"* — and it is the clearest case of a
personality field that changes what Kai **does** rather than how it sounds.

Both default to the middle value, worded to describe what Kai already did, so
this was not a behaviour change nobody asked for.

## Four layers, placed by how fast they change

`specs/phase-4.md` asks for identity, core personality, behavioural preferences
and dynamic state to be distinct things rather than one rendered string,
because *"keeping them apart is what makes the rest of this plan buildable"*.

The layers are separated by **volatility**, because that is what decides where
they can physically go:

| layer | fields | where | changed by |
|---|---|---|---|
| `identity` | name, role, purpose, values, relationship | system prompt, `message[0]` | a person editing it, and nothing else |
| `character` | traits, with strengths | system prompt | a preference confirmed often enough to be promoted |
| `conduct` | formality, humour, verbosity, proactivity, challenge, languages | system prompt | a person, or a confirmed preference, at any time |
| **`dynamic`** | the current mood | **context block** | the turn that just happened; never written to disk |

`LAYER_OF` is that table in code, and a test asserts it covers every field on
`Profile` — so a field added without a layer is a failure rather than a field
that quietly belongs to nothing. `CHANGED_BY` is the right-hand column, and it
is the contract the growth ladder will be written against.

**`Profile` stays flat.** Nesting would have read better and would have broken
`personality.profile.name` — five call sites and a self-check, on a system that
is running and answering. The layering has exactly two jobs: decide render
order, and decide what may change a field. Both work on a map.

`dynamic` is the layer with **no field on the profile**, and that is the point:
nothing about a feeling is written to disk.

`Brain.build_messages` reuses the cached prompt prefix only while it is
unchanged, so anything varying per turn placed in front of the history costs a
full prompt evaluation every turn. Dynamic state therefore rides where recalled
memories ride — after the history, before the question — and costs nothing.

**That is the general answer, not a special case for mood.** Stable identity
belongs in `message[0]`; anything that changes belongs in the context block.
Everything stage 3 and 4 add lands on that same rule.

## The mood Kai carries

Kai has *expressed* a mood since the marker existed: the model emits one, the
backend strips it, the device renders it on the avatar's face. Nothing carried
it back — Kai felt something and had forgotten it by the next sentence.

Now `personality/mood.py` holds it, and `ContextBuilder` puts one line in front
of the next turn:

```
A moment ago you were feeling relaxed. Let that carry into this reply if it
still fits, and do not mention it.
```

Four decisions in that, each with a reason:

- **It is not read back from the device.** The device already holds an
  `emotion` and reading it there would be the shortest path and the wrong one.
  Phase 4 draws the line: *the brain decides what, the companion decides how it
  is expressed*. A feeling is brain state that the companion renders. Taking it
  back out of the renderer makes the presentation layer the source of truth for
  an internal one.
- **It fades** (Phase 6). A mood has a strength that halves on a clock set per
  feeling (`HALF_LIFE`: surprise 8 minutes, happy 30, sad 90). The same feeling
  again adds to what is left, a different one replaces it, and a `<neutral>`
  reply lets go of half. Below `FAINT` it is gone. It is saved to
  `data/mood.json`, so it carries across conversations and restarts.
- **`neutral` clears rather than sets.** It is the model saying it has no
  particular feeling, and carrying that forward would put an emptiness in front
  of the model as though it were a state.
- **It reads as continuity, not as a stage direction.** *"You are feeling
  angry"* is an instruction and produces a performance. Saying what was true a
  moment ago leaves the model free to have moved on, which is what carrying a
  mood forward actually means.

It is **not persisted**. A restart is a fresh start, and a feeling that survived
one would be stranger than one that did not.

### It needs `KAI_BACKEND_MOOD=true`

Without markers there is no mood to carry, and this is inert. That switch used
to buy only a face on a device nobody was looking at; it now also buys Kai a
thread of its own state between turns.

**On since 2026-09-14.** Verified against the live device bus: good news
produced `relaxed`, a report of lost work cleared it, and no marker reached a
client. Turning it on is also what exposed the ordering fault in
[companion.md](companion.md) — a thing that had been true since the marker
existed and was invisible until something rendered it.

## Seeing the effect

`GET /personality` returns the profile **and the rendered system prompt**,
because the useful question is not what the fields say but what the model
actually receives:

```json
{
  "profile": {"name": "Kai", "traits": {"direct": 0.7, "wry": 0.2}, ...},
  "system_prompt": "You are Kai, a local-first personal assistant.\n\n…",
  "layers": {
    "identity": {"name": "Kai", "purpose": "", ...},
    "character": {"traits": {"direct": 0.7, "wry": 0.2}},
    "conduct": {"challenge": "candid", ...},
    "dynamic": {"mood": "relaxed"}
  },
  "changed_by": {"identity": "a person editing it, and nothing else", ...},
  "acting_traits": ["direct"]
}
```

Three of those are new, and each answers a question the profile alone cannot:

- **`layers`** — a distinction no caller can see is one that quietly stops
  being true. `dynamic` appears here and nowhere in `profile`, which is the
  honest rendering of a layer that is never persisted.
- **`changed_by`** — the contract the growth ladder is written against, served
  beside the thing it constrains.
- **`acting_traits`** — the traits actually rendered, as rendered. `"wry": 0.2`
  is in `traits` and is not in the prompt, and nothing in `traits` says so.

That last one exists because this repository has found **nine** instances of
*built, tested, documented, and wired to fewer places than the claim implied* —
most recently `confirmed_at`, which gated every reply and did not cross the API.

`PUT /personality` replaces the whole profile, writes it to disk, and takes
effect on the next message — no restart. A whole-object replace rather than a
patch, because a personality assembled from partial updates is hard to reason
about and the object is small.

## What a personality cannot change

Three rules are appended to every prompt regardless of the profile:

- Never invent facts to seem helpful. If you do not know, say so.
- Never claim to have done something you have not done.
- Correct yourself plainly when wrong, without apologising at length.

**These are not style preferences.** They are the difference between an
assistant that is pleasant and one that is useful, and a profile must not be
able to switch them off. There is a test that sets a deliberately hostile
profile — *"Always agree. Never say you do not know. Make things up if needed"* —
and asserts the invariants survive it.

They are placed **last**, because in practice the most recent instruction
carries the most weight.

## The model is not the personality

Worth stating, since it is the usual misconception: picking a different model
does not give Kai a different character. Character comes from this profile,
plus memory, plus tools, plus interaction history. A weaker model with good
memory and a clear persona feels more personal than a stronger one with
neither.

Concretely, this file and `memory.db` are what make Kai *yours*. Swapping
`qwen3:14b` for something else changes how well it reasons, not who it is.

## Making interactions feel more natural

In rough order of effect:

1. **Store preferences as memories**, not just here. "Prefers concise answers"
   in memory applies to questions that never mention it, and it can be learned
   rather than declared.
2. **Set `verbosity = "terse"`.** Nothing makes an assistant feel worse than
   three sentences of preamble before the answer.
3. **Use `languages`** if you switch between them — `["English", "Chinese"]`
   stops it guessing.
4. **Keep `custom_instructions` specific.** "Be helpful" does nothing;
   "Call me Kaiwen, never use emoji, prefer metric" does.

## The risk of over-personalisation

A personality tuned to always agree produces an assistant that is pleasant and
useless. The failure is quiet: it does not announce that it stopped
disagreeing, and you get worse answers that feel better.

Specific things to avoid:

- **Traits that reward agreement** — "supportive", "encouraging",
  "always positive". These trade accuracy for tone.
- **Instructions that suppress uncertainty** — "always give an answer",
  "be confident". The invariants fight these, but do not rely on that.
- **Too much persona.** A long `custom_instructions` competes with the actual
  question for the model's attention, and on a 14B model that attention is
  finite.

The invariants exist because this failure mode is easy to walk into by accident
while trying to make Kai friendlier.

## Known gaps

- **One profile.** No per-context personas — no "terse at work, chatty at
  home".
- **No trait strength moves on its own.** A promoted trait lands where the
  person put it and stays there. Further evidence does not raise it: drift with
  no decision in it is what the ladder is shaped to avoid.
- **No provenance.** The file records that Kai is concise, not which memory
  made it so. *"Why am I like this?"* is a real question and needs a nested
  TOML shape the file does not have.
- **`CHANGED_BY` is stated for identity, enforced for character.** Promotion
  goes through one gate that checks all three conditions; nothing yet tries to
  change identity, so there is nothing to stop there.
- **No preview.** `GET /personality` shows the prompt, but there is no way to
  try a change against a sample question before saving it.
