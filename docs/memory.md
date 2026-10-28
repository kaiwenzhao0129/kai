# Memory

## Phase 22: trusted context and review controls (local)

The chat path still uses the existing SQLite conversation history (up to 20
recent turns), confirmed standing preferences, topical saved memories, relevant
earlier-turn excerpts, and recent summaries only when a user asks to resume.
Topical saved recollections passed to the model state their kind, origin,
source, and date. Confirmed standing preferences remain in their existing
separate block and are identified in the optional client cue. Inferred items
are explicitly tentative; a generated summary is a paraphrase rather than a
quotation. No new memory store or background process was added.

The live chat reply can expand **Saved context supplied** to see which retained
records were supplied to that turn. The model may not have used every item.
Greetings and small talk do not request saved records, even when a semantic
search would find weakly similar items. No internal prompt is shown. The
answering route is separate from the browser's device label.

In **Settings → Room → Review saved memories**, the owner can inspect source
and origin, correct one record, forget it, or export retained records as JSON.
This private view requires the existing bearer admin token for
`GET /memory/export`, `PUT /memory/{id}`, and `DELETE /memory/{id}`. The token is
kept in the input field only while Settings stays open and is not written to
browser storage. The ordinary signed-in cookie still cannot read the export or
mutate memory. Corrections become explicit confirmed statements; deletion and
source tombstones still follow the existing store rules across devices. An
unavailable memory store leaves chat usable and reports the missing context.

See [Phase 22 local handoff](phase-22-local-handoff.md) for tests and physical
acceptance steps.

## Phase 16: cross-day recall and user control

Kai uses the existing SQLite memory and conversation tables. A recalled item now
labels its kind, whether it is an explicit statement, an unconfirmed inference,
or a summary, its source, and its recording date. Only relevant topical matches
and confirmed preferences are used as long-term context. Recent conversation
summaries bridge a new chat when the user asks to resume; unrelated questions
do not receive them. Starting a new chat remains explicit and
does not erase stored long-term memory.

`GET /memory/export` returns all retained long-term records with timestamps,
source and evidence list. `PUT /memory/{id}` with `{"content":"..."}` replaces a
record with a confirmed user correction. `DELETE /memory/{id}` forgets it.
Forgetting or correcting a conversation-derived record suppresses that source
conversation from automatic excerpt retrieval and future distillation, and
removes other memories derived from the same source. The verbatim conversation
is still available as chat history; `DELETE /memory/conversations/{id}` removes
that transcript. A diary entry for a day containing forgotten turns is excluded
from automatic prompt context, though the diary entry remains directly
readable until the user deletes it. These mutation and export endpoints require
the bearer token;
the signed-in browser cookie cannot use them.

What Kai keeps, and what it deliberately does not.

## Two kinds, because humans have two

**Short-term** is the current conversation, stored verbatim as turns.
**Long-term** is distilled — facts, preferences, projects, decisions, summaries.

The goal is explicitly **not** to store every conversation. A system that
remembers everything is as unusable as one that remembers nothing: the useful
signal drowns. Long-term memories are written on purpose, deduplicated on
insert, and ranked by importance 1-5.

| Kind | What it holds | Example |
|---|---|---|
| `fact` | true of the world or the user | "The host has an RTX 3080" |
| `preference` | how Kai should behave | "Prefers concise answers" |
| `project` | ongoing work | "Building Kai" |
| `decision` | a choice made, so it is not relitigated | "Chose Qwen over Llama" |
| `summary` | a compressed conversation | written by `summarize()` |

Types are separate because they are *recalled* differently. A preference should
surface almost always; a decision matters when its subject comes up.

## One file

Everything lives in `{data_dir}/memory.db`, mode `0600`.

```bash
cp memory.db backup.db          # the entire backup procedure
sqlite3 memory.db 'select * from memories'   # the entire inspection procedure
```

That was a deliberate constraint from `specs/05-memory.md`: backups are declined
for this deployment, which makes it *more* important that recovering by hand is
trivial, not less. Memory is the only Kai state that cannot be regenerated from
GitHub.

## The summariser boundary

Memory must not contain AI reasoning. But `summarize()` obviously needs a model.
The resolution is that memory decides **what** to summarise and **where the
result goes**; it never decides what a conversation meant:

```python
memory.summarize(conversation_id, summariser=lambda text: brain.ask(PROMPT + text))
```

The backend supplies that function. Memory never imports the brain — and the
brain never learns memory exists, so it stays stateless. Joining them is exactly
what the backend is for.

The practical payoff: `summarize()` is tested with `lambda text: "a summary"` and
no model, GPU or network.

## Deciding what to remember

For a long time nothing did. Memories had to be written by hand, which meant Kai
remembered exactly what someone had thought to tell it to remember — and nobody
stops mid-conversation to file a preference.

`distil()` closes that. It reads a finished conversation, asks a model what was
worth keeping, and stores the few things that survive:

```python
memory.distil(conversation_id, distiller=brain.ask, limit=5)
```

The boundary is the same one `summarize()` draws, and for the same reason: **the
distiller decides what the conversation meant; memory decides what a memory
is.** So the parser here is deliberately strict — a proposal with an unknown
kind, no content, or content too short to be worth storing is dropped rather
than guessed at. Losing a good line costs less than filing a bad one under the
wrong kind, where it will be recalled at the wrong times forever.

`summary` is the one kind a model may not propose. A summary is written from the
whole transcript by `summarize()`; letting the model file one as though it were
a durable fact about the user is how a memory system fills up with descriptions
of itself.

### Knowing a conversation is over

Nothing declares one over. There is no "end conversation" call, and adding a
button nobody presses would not help. So `settled()` infers it: a conversation
whose last turn is older than `KAI_MEMORY_DISTIL_IDLE_MINUTES` (an hour by
default) has ended in every sense that matters.

The second half of that query is what stops the same conversation being read
back every night forever — it skips any conversation that already has a summary
sourced to it. **The summary is the mark, not the memories**, so a run that
extracted memories and then failed before summarising is retried tomorrow
rather than abandoned half-done. Retrying is cheap because `store()` collapses
identical content; the cost of a retry is only the near-duplicates a model
produces when it rephrases, which is the consolidation gap below and not a new
one.

### When it runs

In the nightly pass, before the diary — `backend/nightly.py`. The order is
deliberate: the diary reads the day's memories as part of its material, so
distilling first is what lets the entry be written knowing what the day was
actually about.

~~That timing is the one real compromise. A conversation that ends at nine in
the morning is not distilled until after midnight, so nothing learned today is
recalled today. Wiring it to an idle timer instead would fix that and cost a
second scheduler.~~ **Fixed 2026-09-28 (Module E), without a second
scheduler.** The existing task scheduler runs `consolidate_memory` every 15
minutes, as the `consolidate-memory` task, which is created like `self-check`
and is the user's to disable. It runs the same `distil_settled` the night does,
with two limits:
- **Only when Kai is quiet:** no turn in *any* conversation for 10 minutes.
  Distilling takes the GPU a reply needs, and nobody mid-conversation should
  wait behind a summary of an earlier one.
- **At most 3 conversations per run.**

A lock keeps the nightly pass and this one from distilling at the same time,
which at midnight they otherwise could. So a morning conversation is summarised
by lunchtime.

| Setting | Default | What it does |
|---|---|---|
| `KAI_MEMORY_CONSOLIDATE_EVERY_MINUTES` | `15` | Daytime consolidation interval; `0` leaves it to the night |
| `KAI_MEMORY_CONSOLIDATE_QUIET_MINUTES` | `10` | Silence across all conversations before it runs |

### The last conversations, by recency

Recall is by relevance, and "what were we just talking about?" is relevant to
nothing: its words are all about the asking. So every turn also carries **the
summaries of the last two other conversations from the past 48 hours**. Each
is trimmed to 300 characters and dated the way a person would say it ("earlier
today at 09:58", "yesterday at 21:23"). The model is told to continue them only
if the person picks up where one left off. A summary that relevance already
surfaced is not repeated. The block changes only when a new summary is
written, so it does not invalidate the KV cache turn by turn.
`ContextBuilder.recent`.

| Setting | Default | What it does |
|---|---|---|
| `KAI_MEMORY_DISTIL_ENABLED` | `true` | Off returns memory to storing only what was written to it deliberately |
| `KAI_MEMORY_DISTIL_IDLE_MINUTES` | `60` | Silence before a conversation counts as finished |
| `KAI_MEMORY_DISTIL_MAX` | `5` | Ceiling per conversation, applied after sorting by claimed importance |

### Measured against the real model

Run against `qwen3:14b` on the host, 2026-09-04, on two hand-written
transcripts. Warm, a distillation costs **~100 tokens in under two seconds**,
and the reply was clean JSON with no fence and no preamble both times — the
tolerant parser earned nothing, which is the outcome to want from it.

Two things the reasoned-about version got wrong, and the measurement caught:

**The prompt used to list the kinds without saying what separated them.** The
model then never once chose `decision` or `project`: a stated decision ("not
going back to llama") came back as a preference, and "what I am doing this
afternoon" came back as a durable fact. One line per kind, plus an explicit
"will this still be true in a month", fixed both.

**Examples in the prompt came back as memories.** The first fix illustrated
each kind with a quoted example. The model copied one of them — `Prefers metric
units` — into its output as though the user had said it. Nothing in the
transcript was about units. That is a fabricated memory arriving through the
front door, and it is exactly the failure a memory system cannot afford, so the
prompt now describes the kinds and quotes nothing.

What remains, at temperature 0.2: mild embellishment. "I am in the middle of
the router work" came back as "is currently working on router-related tasks and
is not available for other activities" — the second clause is not in the
transcript. Small, and not obviously worth a stricter prompt, but it is the
direction to watch.

## Search: keywords, and optionally meaning

`search()` uses SQLite's **FTS5**, which ships with SQLite, so Kai's most useful
feature costs zero dependencies. It has one real limitation, worth stating
plainly:

```python
memory.store("The host has an RTX 3080")
memory.search("GPU")  # -> []   no shared keyword
```

No amount of BM25 tuning fixes that — the words simply are not there. `search()`
is still keyword-only and always will be; what changed is `context_for()`, the
method that actually decides what the model sees.

Free text goes straight into `MATCH`, and FTS5 has its own syntax, so queries
are tokenised and quoted before use. `what's my GPU?`, `a AND b`, `*` and
`col:value` are all searched as words rather than erroring. Common words are
dropped: FTS5 has no stopword list, so `what graphics card do I have` used to
search for `I` as eagerly as for `graphics`, matching every memory containing
it. A question made entirely of common words therefore finds nothing by
keyword, and is answered from meaning and importance instead.

## Semantic recall

With an embedding model configured, `context_for()` runs **both** engines and
fuses them. It is **on by default** (`embeddinggemma`), and the model must
exist on the host first:

```bash
ollama pull embeddinggemma
```

Both objections to having it on answered. VRAM measured at 291 MiB beside the
language model at 16384 context — 10230 MiB becomes 10521 of 12288 — with
generation unchanged at 66.7 tok/s. And a default that assumes a download is
only dangerous if the failure is hard; this one is soft, because
`Memory._vectors_for` never raises. A model that is not there logs a warning
and recall falls back to exactly the keyword search it did before.

To turn it off, the word is `unset` rather than an empty value — empty reads as
"not configured" and falls through to the default:

```bash
KAI_BRAIN_EMBED_MODEL=unset
```

**Task prompts.** Asymmetric embedding models are trained on prefixed text and
are measurably worse without it, so `PROMPT_SCHEMES` carries the prefix pair for
each model family — a query prompt and a document prompt. Measured on the host
with `embeddinggemma`, embedding "what graphics card do I have" against four
stored memories:

| Memory | raw | prefixed |
|---|---|---|
| **RTX 3080 eGPU on PCIe x2** | **0.5046** | **0.3800** |
| Kai runs on a Minisforum Venus box | 0.3535 | 0.1764 |
| I prefer short answers | 0.3728 | 0.1007 |
| the deploy script refuses a dirty checkout | 0.3060 | 0.0617 |

The right memory wins either way, so this is not a correctness fix — fusion is
by rank, and rank one is rank one. What changes is everything below it. Raw, the
three wrong answers sit in a 0.31–0.37 band, and an unrelated *preference*
outranks a topical memory about the very machine being asked about. Prefixed,
they spread from 0.06 to 0.18. Recall returns five memories, not one, so the
composition of the other four is most of what the model actually reads.

A model that is not in the table gets no prompts — correct for symmetric models,
and neutral for an asymmetric one nobody has characterised. Guessing a prefix
would be worse than sending none.

The scheme is part of the vector space identity (`embeddinggemma#gemma`), because
the same model with and without prompts produces two different spaces and a
similarity between them is a meaningless number that would still sort. That is
also what makes editing `PROMPT_SCHEMES` safe: the old vectors stop matching,
`unvectorised()` returns them, and `index()` re-embeds — the same backfill that
turning embeddings on uses.

**Why both.** The two engines fail in different ways. Keyword search cannot
connect "what graphics card do I have" to "RTX 3080 eGPU"; vector search will
happily return something merely topical when an exact term like `kai_deploy`
was meant. Running both and fusing their *ranks* lets agreement win.

**Reciprocal rank fusion**, not score blending. BM25 is unbounded and
corpus-relative; cosine similarity is bounded and absolute. Combining the scores
would mean knowing both distributions; combining ranks needs neither. Each
engine contributes `1 / (60 + rank)`, so a memory both rank highly beats one
that either ranks first alone.

**Vectors are normalised on write**, so similarity is a dot product, and stored
as little-endian float32 in a `memory_vectors` table beside the memories. Search
is a linear scan over every vector — right at a few thousand memories, wrong at
a hundred thousand, where the answer is an index such as sqlite-vec rather than
a faster loop.

**A missing vector is not an error.** It means "not embedded yet", which is why
vectors live in their own table rather than a nullable column. Consequences:

- Turning embeddings on is a *backfill*, not a migration. `memory.index()`
  embeds whatever has no vector, and the backend calls it at startup on the
  same background thread that preloads the model.
- If the model is unreachable, writes still succeed and recall still works —
  it just stays lexical for those memories until `index()` catches them.
  Memory's job is not losing things, and an enhancement to recall must not be
  able to take a write down with it.
- Editing a memory's text drops its vector (a database trigger), so recall
  cannot keep matching words the memory no longer contains.
- Changing the embedding model invalidates nothing explicitly: vectors are
  queried by model name, so the old ones are ignored rather than compared, and
  the next `index()` re-embeds. A similarity between two different embedding
  spaces is a meaningless number that would still sort.

## Privacy

- Nothing leaves the machine. No embedding API, no sync, no telemetry.
- The database is `0600`.
- **`forget(id)` deletes permanently.** Not optional: anything that remembers
  must be able to be told to stop. `DELETE /memory/{id}` exposes it, and the
  FTS index is kept in step by trigger, so forgotten text is not recoverable
  through search.
- **Deleting a conversation cascades to its turns**, and
  `DELETE /memory/conversations/{id}` exposes that. This line described the
  cascade from the start while nothing could reach it: `delete_conversation`
  existed and was tested from Module 5, and no route called it, so a *memory*
  could be forgotten and a *conversation* could not. Conversations are where
  verbatim text lives, which is exactly where something typed by mistake ends
  up. Found the honest way, on 2026-09-08: a live access token was typed into
  the chat box and there was no way to take it back out. No soft delete, no
  undo - a record that survives being deleted is not one anybody can rely on
  having removed.

## One fact, one memory

`store` is idempotent for identical content, and since 2026-09-10 for the same
fact worded differently. The integration audit found this pair in production,
both recalled together on the same prompt:

```
- (fact) The user's sister is named Sam.
- (fact) The user's sister is called Sam.
```

Deduplication was exact-match on content, so two phrasings of one fact took two
of five recall slots — while an embedding for each had already been computed
and was never consulted.

**The threshold is 0.92, and it was measured rather than chosen.** On this
host's embedder:

| similarity | pair |
|---|---|
| 0.9970 | *sister is named Sam* / *sister is called Sam* |
| 0.9423 | *The cat is named Bracket.* / *Bracket is the user's cat.* |
| **0.8143** | *sister is named Sam* / *sister Sam lives in Boston* |
| 0.4937 | *sister is named Sam* / *cat is named Bracket* |
| 0.2057 | *sister is named Sam* / *the eGPU runs at gen 4 x2* |

The threshold sits in the gap below 0.9423 and above 0.8143, and **which side
that 0.8143 falls on is the whole design**: it is the same subject carrying
something new, and merging it would delete the new part — a worse failure than
the duplicate this fixes.

Re-measure if the embedding model changes. A threshold calibrated in one vector
space means nothing in another.

Two details that are not obvious:

- **The comparison uses the `document` prompt scheme, not `query`.** Both sides
  are things being remembered. A cross-scheme similarity comes back the right
  shape and means less, which is the kind of wrong that cannot be seen by
  looking at it.
- **Kind must match.** A `fact` and a `summary` can describe the same events
  and are not the same thing. Candidates are gathered above the threshold first
  and filtered by kind afterwards, so a genuine duplicate ranked behind a
  higher-scoring summary is still found.

With no embedder configured, behaviour is exactly as before: exact-match only.

## Kai proposes; a person confirms

`specs/phase-4.md` is explicit: **no single conversation may permanently
redefine Kai.** Two facts made that a live hazard rather than a distant one:
distillation already proposes `preference` memories from transcripts, and a
preference shapes *every* reply. Without a rung between them, one passing
remark silently became a standing rule.

So `confirmed_at` records when a person agreed a memory may act:

| | stored | recalled and searchable | shapes replies |
|---|---|---|---|
| a preference you stated | yes | yes | **yes**, at once |
| a preference Kai inferred | yes | yes | **no**, until confirmed |
| anything else | yes | yes | as before |

**Only preferences are gated, and the asymmetry is the point.** A fact is a
recollection, surfaced when the question touches it; being wrong about one
costs an odd answer. A preference applies to everything, so being wrong about
one changes who Kai is.

Nothing inferred is hidden. It is stored, recalled and searchable like any
other memory, and `GET /memory/observed` lists what is waiting. What it is not
is *acting*.

Confirmation is per memory — `POST /memory/{id}/confirm`. There is no bulk
confirm and that is not an oversight: agreeing to eleven things at once is not
agreeing to eleven things.

**The console announces it**, under *"What Kai has noticed"*, next to the
writes that are also waiting on you. A gate nothing announces is worse than the
failure it prevents: an inferred preference sitting inert and invisible looks
exactly like having nothing to decide.

What that section shows is **a count, never the sentences**. `auth.py` lets the
diary cookie render `/console` only while what it shows is "status and pending
actions, never memories" — and a preference is a memory. How many are waiting
is status; what they say is not, so the number is server-rendered and the
sentences are fetched with the real token. The same split the approve buttons
already make.

Each one offers *Agree* and *Forget it*. Both, because offering only "agree"
makes the quiet option "leave it there forever".

`inferred=True` is stated by the caller rather than guessed from the `source`
string. The caller is the only thing that knows, and a rule depending on
parsing `"conversation:7"` breaks the first time somebody writes a different
source.

### Two doors, one gate

The first version gated the preference block and missed that `context_for`
returns preferences like any other memory — so an inferred one still reached
the model rendered as `- (preference) ...` whenever it happened to be topical.
The tests found the open door. Both are closed now, and that is the sort of
thing worth writing down rather than quietly fixing.

## How often, and from where

`store()` has always recognised a memory it already holds and bumped it. What
it did not do was record that it had happened **again** — so the signal
`specs/phase-4.md` §4 calls *repeated evidence* was being produced and thrown
away on every duplicate.

`Record.evidence` is how many **distinct sources** arrived at a memory. One
means observed once, which is every memory at the moment it is written.

### Sources, not occasions, and that is the whole design

`distil()` is idempotent *in practice* — it collapses identical content, and
produces near-duplicates when the model rephrases. So a naive counter would let
**one conversation** climb to the promotion threshold by being distilled twice,
which is precisely what `phase-4.md` forbids: *no single conversation may
permanently redefine Kai.*

So evidence is a table keyed on `(memory_id, source)`. The primary key enforces
the property instead of a caller remembering to.

```
store(pref, source="conversation:1")   evidence 1
store(pref, source="conversation:1")   evidence 1   ← same conversation
store(pref, source="conversation:2")   evidence 2
```

A memory stored with **no source** collapses to one row under `unknown`. An
unattributed repeat cannot be shown to be independent, and this number decides
what becomes permanent, so it is not counted as though it were.

`memories.evidence` is a cache of that table's `COUNT(*)`, **recomputed** on
every write rather than incremented, so there is no arithmetic to drift. The
`evidence-consistent` self-check verifies it anyway — the number gates what
becomes permanent, and nothing about a wrong integer looks wrong.

### There is no confidence score

§4 asks for confidence to increase. It does: `evidence` is the number. A
separate float would be a monotone function of an integer — two numbers saying
one thing — and a threshold is easier to argue with when it reads as a count of
conversations.

### Candidates

`EVIDENCE_TO_PROMOTE = 3`. One is the observation itself; two is a coincidence,
and is what a single re-run of distillation could reach if sources were not
counted; three is the smallest number that means *this keeps happening*.

`GET /memory/candidates` lists confirmed preferences that have reached it, with
the sources behind each — a count on its own is a number a person has to trust.
Reading it promotes nothing. `POST /personality/traits` is where a person
decides, and it asks for an adjective, because a preference is a sentence and a
trait is not. See [personality.md](personality.md).

**Two gates in series.** A preference that is not yet allowed to shape a single
reply has no business becoming part of who Kai is, however often it has been
noticed. And a **fact** is never a candidate: being reminded of a recollection
often does not make it part of a character.

## A preference is not a topic

`Kind` exists because "a preference should surface almost always; a decision
matters when its subject comes up". `context_for` promised the first half —
*"a stated preference still applies to a question that never mentions it"* —
and delivered it only while the search returned fewer results than the recall
budget. Which is to say, only while memory was nearly empty. Measured:

```
12 topical facts + one preference at importance 5, budget 5
"what is in the gaming pc?"  ->  ['fact', 'fact', 'fact', 'fact', 'fact']
```

The preference lost to topical relevance every time, at the **highest
importance there is** — and it got worse as memory became useful, which is the
wrong direction for a defect to move in.

So preferences stopped competing. They ride in a block of their own, capped at
`PREFERENCE_LIMIT`, stated as rules rather than recollections, and filtered out
of the recalled list so one that also matches the question is not said twice as
two different kinds of claim.

They still count toward `recalled`: that number answers "did memory contribute
to this turn?", and a turn carrying three preferences and no topical memory did
not contribute nothing.

## Shared, and one persona's own

Memories are about the user, so they are shared by every persona. The one
exception is a preference that belongs to a character: "Rin calls the user
Master" is Rin's arrangement, not how the user wants to be answered by anyone.

- `memories.persona_id` holds it. NULL is shared, and only a preference can be
  anything else.
- `Scope(persona_id)` is what a reader sees: shared memories plus that
  persona's. `Scope(None)` is Kai herself. Passing no scope sees everything.
- A preference arrived at under two personas becomes shared.
- Distilling a persona's conversation labels its lines with its name, so what
  the character said is never recorded as a fact about the user. See
  `specs/language-canvas-persona.md` §7.

## Two things to search, and they answer different questions

`search` looks through **memories** — what Kai distilled. `search_turns` looks
through **turns** — what was actually said. Both are needed: a memory says *"the
eGPU is on a PCIe 4.0 x2 link"*, a turn says what you asked about it at the time
and how you put it.

Only the first existed until 2026-09-09, so *"what did I say about the eGPU in
August"* had no answer — `recall_conversations` could list and read, and not
find. `turns_fts` is the same external-content FTS5 arrangement as
`memories_fts`, with two differences worth knowing:

- **No update trigger.** A turn is written once and never edited. One added for
  symmetry would be dead weight pretending to be careful.
- **A one-time rebuild** at schema 3. The triggers only index turns written from
  then on, so every earlier message would be silently unsearchable. An empty
  *vector* table degrades to keyword search; an empty *full-text* index means
  "you said that and Kai cannot find it", which is a different kind of wrong.

Deleting a conversation takes its messages out of the index, because the delete
trigger fires on the foreign-key cascade. That is not obvious, so there is a
test rather than an assumption: a search index outliving a deletion would
quietly undo the only reason anybody deletes a conversation.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/memory/store` | remember something (idempotent) |
| `POST` | `/memory/search` | keyword search over memories |
| `GET` | `/memory/recall` | most important memories |
| `GET` | `/memory/observed` | inferred, not yet agreed to |
| `POST` | `/memory/{id}/confirm` | agree that one may act |
| `GET` | `/memory/candidates` | agreed to, and seen often enough to promote |
| `DELETE` | `/memory/{id}` | forget permanently |
| `POST` | `/memory/conversations` | start one |
| `POST` | `/memory/conversations/{id}/turns` | record a turn |
| `GET` | `/memory/conversations/{id}/turns` | history |
| `DELETE` | `/memory/conversations/{id}` | forget a whole conversation |
| `POST` | `/memory/summarise` | compress via the brain |

## Concurrency

The backend serves from a thread pool, so the connection is opened with
`check_same_thread=False` and every write goes through an `RLock` — serialised
by us rather than refused by SQLite. WAL is on so a reader is not blocked by a
writer.

## Known gaps

- **Semantic recall is unmeasured.** It is off by default, and it has never
  run against a real embedding model — the tests use a hand-made three-axis
  stand-in. The fusion constant, the similarity floor and the candidate depth
  are all reasoned defaults, not tuned ones.
- **`search()` is still keyword-only** (above). Only `context_for()` fuses.
- **The stopword list is English.** FTS5 emits a CJK run as a single token, so
  nothing is wrongly dropped, but Chinese gets no equivalent filtering.
- **The distiller embellishes slightly.** It adds clauses the transcript does
  not contain (above). Measured once, on two transcripts, at one temperature —
  which is enough to have found two real faults and not enough to call the
  prompt tuned.
- **Distillation is nightly, not on close.** Nothing learned today is recalled
  today (above).
- **No consolidation.** Near-duplicates ("likes concise answers" versus
  "prefers concise replies") both survive; only exact matches deduplicate.
- **Evidence is never forgotten.** A preference observed three times in March
  is still a candidate in September. There is no decay, and an argument for one
  would need to say what a preference stopping is evidence *of*.
- **`limit` on history is a turn count, not a token count.** A long conversation
  can still exceed the model's context.
# Episodic semantic recall

Conversation turns stay in SQLite and remain searchable through FTS. The
consolidation worker now also embeds settled turns with the configured local
embedding model and stores vectors beside the turns. Chat recall fuses FTS and
cosine-similarity ranks, excludes the active conversation, respects persona
scope, and labels retrieved excerpts as historical quoted context. If local
embeddings are unavailable, lexical recall continues to work.

## Conversation relevance (local review, 2026-10-27)

`context_for()` returns keyword or semantic matches; importance no longer
appends unrelated confirmed preferences. A generic greeting skips saved-memory
and earlier-turn retrieval entirely. Confirmed response-style preferences may
still guide a substantive answer; topical preferences must match the question.
The active conversation's recent turns continue through the chat route, so a
related follow-up still has immediate context. The UI only shows a saved-memory
cue for records actually included in the answer context. Semantic similarity
remains uncalibrated against the live embedding model, so review borderline
retrievals after deployment before tuning the threshold.
