# Knowledge

Module 15. What Kai knows, and how the things it knows relate.

Specification: [`specs/15-knowledge.md`](../specs/15-knowledge.md).

## Memory is not knowledge

| | memory | knowledge |
|---|---|---|
| holds | what was said | what is true |
| shape | text, ranked | nouns and edges |
| answers | "what did I say about X" | "what is X, and what is it part of" |
| duplicates | deduplicated on insert | impossible — an edge is unique |

Ask memory about the gaming PC and you get sentences mentioning it. Ask this and
you get the machine, what is in it, what that runs, and what that serves:

```
Gaming PC ──contains──▶ RX 9070 XT
          ──runs──────▶ LM Studio ──serves──▶ Qwen3-14B
```

## Where the graph comes from

Nightly, from the memories distillation just kept — not from raw transcripts.
`learn` has existed since Module 15, has always taken a `memory_id` so an edge
can say which memory it came from, and until 2026-09-10 nothing called it that
way. The graph held **zero entities** while every turn asked it for context.

**Only some memories qualify.** Extraction is good on facts, measured against
the live model:

```
"The eGPU is an ADT-Link UT3G enclosure connected over USB4,
 running an RTX 3080."
    eGPU ──contains──▶ ADT-Link UT3G enclosure
    eGPU ──uses──────▶ USB4
    eGPU ──runs──────▶ RTX 3080
```

and bad on the episodic:

```
"The user greeted Kai, the local-first personal assistant."
    The user ──greeted──▶ Kai
```

That second edge is true, useless and permanent — a fact about one moment
rather than about the world — and a graph full of them is exactly the pile of
confident guesses this page warns about below. **An empty graph is better than
a noisy one.**

So the boundary is drawn on memory `Kind`, which already carries the
distinction:

| kind | learned | why |
|---|---|---|
| `fact` | yes | "something true about the world or the user" |
| `project` | yes | a noun with relations |
| `decision` | yes | "chose Qwen over Llama" — relational, durable |
| `preference` | **no** | how *Kai* should behave: personality's material |
| `summary` | **no** | "a compressed conversation" — episodic by definition |

Extraction runs between the memories and the summary, because the summary is
the mark that says a conversation is done. A crash before it leaves the
conversation owed and re-runs all three writes, which is safe: `store`
collapses identical content and a relation is `INSERT OR IGNORE` on
`(subject, predicate, object)`.

One conversation's extraction failing costs neither the memories nor the
summary.

## Provenance is not optional

Every relation records a `source`: `user`, `model`, or `system`. A graph
asserting *Gaming PC runs LM Studio* with no attribution cannot be corrected,
cannot be audited, and cannot answer "how do you know that" — which makes it a
pile of confident guesses with a diagram.

It matters most for `model`. The useful way to populate this is to have a model
read memory and propose facts, and a model proposing facts is exactly the thing
that has to be reversible:

```bash
curl -X DELETE localhost:8000/knowledge/source/model
```

That undoes an entire bad extraction run without touching a word a person
stated. A relation can also carry `memory_id`, pointing back at the sentence it
was read out of — so knowledge links to text rather than storing a second copy
of it.

## Names are matched loosely, on purpose

`RX 9070 XT`, `rx-9070-xt` and `RX  9070  XT` are one thing. `Venus` is found by
`MS-01` or `kaiwen-venus-series` if those are registered as aliases.

The trade-off is real and chosen: tolerant matching occasionally merges two
things that a person can separate again, while strict matching hides what you
asked for and looks like Kai simply not knowing. In practice `Qwen3-14B` and
`qwen3:14b` become one entity, which happens to be right and would not always
be.

**An ambiguous name resolves to nothing rather than to a guess.** Two entities
called `Venus` — a machine and a place — mean `one("venus")` returns `None` and
no fact is attached. A wrong edge is worse than a missing one, because it reads
back as true and gets reasoned from.

Kinds are a small closed set: `person`, `place`, `project`, `machine`,
`organisation`, `document`, `concept`. They exist to make "show me every
machine" answerable, not to classify the world — anything finer goes in
`attributes`, which is free-form for that reason.

## It reaches the model

This is the part that makes it more than a side database. When a prompt names
something Kai knows, its neighbourhood is put in front of the model — labelled
as a *different kind of claim* from a recollection:

```
Things you remember about this user. Use them when relevant; do not mention this list.
- (fact) Venus is noisy at night

What you know about the things mentioned, as facts rather than recollections:
Venus (machine): the always-on runtime
- Venus contains RTX 3080
- Venus runs Ollama
```

Kept separate deliberately. A memory is something that was said; a relation is
something Kai holds to be true and can name a source for. Blurring them invites
the model to treat a remembered offhand remark as established fact.

Both sit in the same per-question block, behind everything stable, for the cache
reason `Brain.build_messages` explains: anything that varies per turn must not
sit in front of anything that does not.

## Learning from prose

```bash
curl -X POST localhost:8000/knowledge/learn \
  -d '{"text": "The gaming PC has an RX 9070 XT and runs LM Studio.", "memory_id": 41}'
```

The model proposes; the module decides what a relation is, normalises the
predicate, and stamps `model` on every edge. A proposal missing a field is
dropped rather than guessed at, an unknown kind becomes `concept` rather than an
error — losing a good fact over a bad label would be the wrong trade — and a
reply that is not JSON at all learns nothing.

The module never imports the brain. The extractor arrives as a callable, the
same shape memory uses for its summariser.

## What a query here can and cannot answer

**Can:** what something is, what it contains, what it is part of, what runs on
it, out to three hops. What Kai knows about every machine. Which facts came from
a model rather than from you. Which sentence a fact was read out of.

**Cannot:**

- **Anything requiring inference.** Kai does not conclude that because A
  contains B and B runs C, A runs C. Transitive reasoning over a graph a model
  populated is a confident-nonsense generator, and every wrong edge would breed
  more.
- **Anything beyond three hops.** A neighbourhood that becomes the whole graph
  is not context — it is the same problem as dumping all of memory, one
  abstraction up.
- **Anything only expressible as a paragraph.** If a fact does not fit a subject,
  a verb and an object, it belongs in memory with a link. This is not a second
  place for sentences to live.
- **Document contents.** A document can be an entity pointing at a path;
  chunking and indexing its text is memory's job and it already has hybrid
  search.

## When the graph and reality disagree

Nothing here notices. An edge says `Venus runs Ollama` until somebody removes
it, and if Ollama is uninstalled tomorrow the graph will keep saying so —
confidently, in a prompt.

Three things soften that and none of them fix it:

- **Conflicts are surfaced, not resolved.** Asserting `Venus runs llama.cpp`
  does not overwrite `Venus runs Ollama`; `GET /knowledge/conflicts` shows both.
  A machine can genuinely run two things, so an automatic overwrite would
  destroy a true fact to make room for another true fact.
- **Everything is attributable**, so a wrong claim can be traced to whoever made
  it and removed by source.
- **Nothing is inferred**, so one wrong edge stays one wrong edge.

The real answer is that facts about live systems belong to the modules that
observe them — [`nodes.md`](nodes.md) probes a machine and knows within seconds.
Knowledge is for the things that change slowly: who you are, what your projects
are, what is part of what.

## Endpoints

```bash
curl -X POST localhost:8000/knowledge/entities \
  -d '{"name":"Venus","kind":"machine","aliases":["MS-01"],"attributes":{"vram":"12GB"}}'

curl -X POST localhost:8000/knowledge/relations \
  -d '{"subject":"Venus","predicate":"runs","object":"Ollama","subject_kind":"machine"}'

curl 'localhost:8000/knowledge/entities?kind=machine'
curl 'localhost:8000/knowledge/entities/1?depth=2'
curl 'localhost:8000/knowledge/context?text=how+is+venus+doing'
curl 'localhost:8000/knowledge/conflicts?subject=Venus&predicate=runs'
curl -X DELETE localhost:8000/knowledge/source/model
```

Adding an entity that already exists **merges** rather than replaces: learning a
new alias must not discard the attributes something already had. Asserting a
relation twice changes nothing — that idempotence is what stops nightly
extraction growing the graph without learning anything.
