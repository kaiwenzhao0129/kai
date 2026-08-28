# Module 15 — Knowledge System

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Module 5. Knowledge is derived from what memory
already holds, and must not become a second place that sentences live.

---

**Memory is not knowledge.** Memory keeps what was said; this keeps what is
true, and how the true things relate to each other.

```
Gaming PC ──contains──▶ RX 9070 XT ──runs──▶ LM Studio ──serves──▶ Qwen3-14B
```

Ask memory about the gaming PC and it returns sentences that mention it. Ask
knowledge and it returns the machine, what is in it, what that runs, and what
that serves — which is a different kind of answer and the reason this module
exists.

## What it is for

```
You
├── UCSD
├── Kai Project
│   ├── Venus
│   ├── Gaming PC
│   └── Edge Device
├── People
├── Locations
└── Documents
```

## The rule that keeps this honest

**Every relation records where it came from.** A graph that asserts *Gaming PC
runs LM Studio* with no source cannot be corrected, cannot be audited, and
cannot answer "how do you know that". Provenance is not a nice extra here; a
knowledge base without it is a pile of confident guesses.

That matters more than usual because the interesting way to populate this is to
have a model read memory and propose facts — and a model proposing facts is
exactly the thing that needs to be attributable and reversible.

## Requirements

- Entities with a kind, a name, aliases, and free-form attributes.
- Relations between entities, each carrying its source and when it was learned.
- Find an entity by name or alias, tolerantly.
- Walk outward from an entity to a chosen depth.
- Render a neighbourhood as something a model can read.
- Learn from text using a caller-supplied extractor, exactly as memory takes a
  summariser — this module must not import the brain.
- Everything proposed by a model is attributable and can be removed.

## What must not happen

- **No second store of sentences.** Memory owns text. An entity is a noun and
  some structure; if a fact only makes sense as a paragraph, it belongs in
  memory with a link, not here.
- **No silent contradiction.** Learning the same relation twice must not create
  a duplicate. Learning a *conflicting* one must be visible rather than
  overwritten — being wrong loudly beats being wrong quietly.
- **No importing the brain.** The extractor arrives as a callable.

## Deliberate non-goals

- **No inference.** Kai does not conclude that because A contains B and B runs
  C, A runs C. Transitive reasoning over a graph a model populated is a
  confident-nonsense generator.
- **No document ingestion.** A document can be an entity pointing at a path;
  chunking and indexing its contents is memory's job and it already has hybrid
  search.
- **No ontology.** Predicates are normalised free text. A controlled vocabulary
  for one person's life is a research project with a very small user base.

## After completion

- State what a query over this can and cannot answer.
- Say what happens when the graph and reality disagree.
