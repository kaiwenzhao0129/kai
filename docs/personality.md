# Personality

How Kai communicates, kept out of code.

The profile lives at `{data_dir}/personality.toml`. Changing how Kai sounds is
editing a text file — not a code change and a redeploy.

```toml
# Kai's personality. Edit freely; it is read at startup.

name = "Kai"
role = "a local-first personal assistant"
formality = "neutral"        # casual | neutral | formal
humour = "dry"               # none | dry | playful
verbosity = "balanced"       # terse | balanced | detailed
traits = ["direct", "candid about uncertainty"]
languages = []               # empty = mirror whatever the user writes
custom_instructions = ""
```

`traits` are **adjectives** — they render as "You are X, Y.", so a verb phrase
there produces broken English.

## Three layers, placed by how fast they change

`specs/phase-4.md` asks for personality to be *"more than instructions in a
prompt"*, in three layers: stable core traits, behavioural tendencies, and
dynamic state. The integration audit found only the first two, both rendered
into a **513-character system prompt that is byte-identical on every turn** —
while memory reached the same turn retrieved, ranked and different every time.

The layers are separated by **volatility**, because that is what decides where
they can physically go:

| layer | example | where | why |
|---|---|---|---|
| core | name, role, traits, invariants | system prompt, `message[0]` | stable, so it stays in the KV cache |
| tendencies | formality, verbosity, humour | system prompt | also stable |
| **dynamic state** | the current mood | **context block** | changes *within* a conversation |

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
- **It expires**, after `FRESH_FOR` (30 minutes). A mood from three hours ago is
  a stale flag, not a mood; someone back from lunch should not meet a Kai still
  annoyed about a tool failure.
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

## Seeing the effect

`GET /personality` returns the profile **and the rendered system prompt**,
because the useful question is not what the fields say but what the model
actually receives:

```json
{
  "profile": {"name": "Kai", "verbosity": "terse", ...},
  "system_prompt": "You are Kai, a local-first personal assistant.\n\n…"
}
```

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
- **Nothing learns the profile.** Kai does not notice you always ask for
  shorter answers and adjust; you edit the file. Memory is the closer
  mechanism.
- **No preview.** `GET /personality` shows the prompt, but there is no way to
  try a change against a sample question before saving it.
