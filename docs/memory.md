# Memory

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

## Search is keyword, not semantic

Search uses SQLite's **FTS5**, which ships with SQLite. Kai's most useful
feature therefore costs zero dependencies.

It also has a real limitation, and it is worth stating plainly:

```python
memory.store("The host has an RTX 3080")
memory.search("GPU")        # -> []   no shared keyword
```

There is a test asserting exactly this, so nobody discovers it by surprise.

Two mitigations:

1. **`context_for(prompt)`** returns search hits *plus* important memories that
   did not match. A stated preference still applies to a question that never
   mentions it.
2. **Embeddings** would close the gap properly — store a vector per memory,
   rank by cosine similarity, keep FTS for exact terms. The interface does not
   change, which is why it is worth deferring rather than guessing now.

Free text goes straight into `MATCH`, and FTS5 has its own syntax, so queries
are tokenised and quoted before use. `what's my GPU?`, `a AND b`, `*` and
`col:value` are all searched as words rather than erroring.

## Privacy

- Nothing leaves the machine. No embedding API, no sync, no telemetry.
- The database is `0600`.
- **`forget(id)` deletes permanently.** Not optional: anything that remembers
  must be able to be told to stop. `DELETE /memory/{id}` exposes it, and the
  FTS index is kept in step by trigger, so forgotten text is not recoverable
  through search.
- Deleting a conversation cascades to its turns.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/memory/store` | remember something (idempotent) |
| `POST` | `/memory/search` | keyword search |
| `GET` | `/memory/recall` | most important memories |
| `DELETE` | `/memory/{id}` | forget permanently |
| `POST` | `/memory/conversations` | start one |
| `POST` | `/memory/conversations/{id}/turns` | record a turn |
| `GET` | `/memory/conversations/{id}/turns` | history |
| `POST` | `/memory/summarise` | compress via the brain |

## Concurrency

The backend serves from a thread pool, so the connection is opened with
`check_same_thread=False` and every write goes through an `RLock` — serialised
by us rather than refused by SQLite. WAL is on so a reader is not blocked by a
writer.

## Known gaps

- **Search is not semantic** (above). The biggest one.
- **Nothing decides what to remember.** A human or an explicit call must store
  memories; Kai does not yet notice "that was worth keeping". That is the
  natural next step, and it needs the brain, so it belongs to whatever composes
  them — not here.
- **Summaries are not automatic.** Nothing summarises a conversation on close.
- **No consolidation.** Near-duplicates ("likes concise answers" versus
  "prefers concise replies") both survive; only exact matches deduplicate.
- **`limit` on history is a turn count, not a token count.** A long conversation
  can still exceed the model's context.
