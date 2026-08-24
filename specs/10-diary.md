# Module 10 — Diary

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 2, 5 and 9, all of which are built. Adds no infrastructure: new tables in the existing `memory.db`, and a page served by the existing backend.

---

You are building Kai's diary.

Once a day, Kai writes a short first-person account of the day in her own voice.
The user reads it in a browser. That is the whole feature.

## This is not the memory system

Kai already stores two things. The diary is a third, and the distinction is the
reason this module exists at all.

| | holds | written for | read by |
|---|---|---|---|
| `turns` | verbatim messages | context | the model |
| `memories` | facts, deduplicated, subject-tagged, third person | retrieval | the model |
| `diary_entries` | one narrative account per day, first person | reading | **the user** |

Memory is terse because something has to fit it into a prompt. A diary is
narrative because someone has to want to read it. Those are opposite pressures,
and they do not belong in one table.

## The diary is write-only

**Kai does not read her diary back as fact.** Entries are generated from turns
and memories, stored, and served. Nothing puts them back into a prompt.

This is a correctness constraint, not a preference. The diary is the least
verified text in the system — it is the only place Kai writes prose that nothing
checks. Feed it back in as ground truth and small embellishments compound across
days into a confident memory of things that never happened, in a store the user
reads for pleasure rather than audits.

Continuity — feeding yesterday's entry back so the writing has a thread — is a
plausible later change and is **out of scope here**. If it is ever added, an
entry must enter the prompt labelled as *what Kai wrote*, never as what happened.

## Storage

The same database: `{data_dir}/memory.db`, tables created if absent exactly as
the existing schema is. Backups are declined for this deployment and the entire
recovery story is `cp memory.db elsewhere`. A second file silently breaks the
one durability property this project has.

Own the tables through your own connection and your own `SCHEMA`, and leave
`PRAGMA user_version` alone — it belongs to `kai.memory.store`. That is the
planner's precedent, which already shares this file the same way. A second
writer bumping a version another module owns is how two modules end up
disagreeing about what a number means.

```sql
CREATE TABLE IF NOT EXISTS diary_entries (
    id               INTEGER PRIMARY KEY,
    entry_date       TEXT    NOT NULL UNIQUE,  -- local date, YYYY-MM-DD
    title            TEXT,
    body             TEXT    NOT NULL,
    mood             TEXT,
    model            TEXT    NOT NULL,
    personality_hash TEXT    NOT NULL,
    created_at       TEXT    NOT NULL
);
```

`model` and `personality_hash` earn their columns. Personality is a file the
user is expected to edit, and the interesting thing about a year of diary
entries is watching the voice change — which is only legible if each entry
records which version of her wrote it.

`entry_date` is a **local** date, not UTC. A diary is a human artifact and must
agree with the day the user actually had. It is unique because a day has one
account of itself.

## Writing an entry

- **Sources.** The turns from that local day, and the memories created or
  updated that day. Not the whole database, and not every turn if the day was
  long — respect `Budget` as the brain already does.
- **Voice.** `Personality.system_prompt()`, plus a diary-specific instruction
  block. Do not build a second personality system, and do not hardcode a tone
  here. The point of Module 9 was that this is data.
- **Output.** A title, a body of roughly 150–400 words, and a mood of one word.
- **Cost.** One generation per day against a resident model. This is free and
  should not be engineered as though it were not.
- **Idempotent.** Writing a date that already has an entry replaces it. Running
  the writer twice must never produce two accounts of one day.
- **Empty days.** A day with no turns and no new memories gets **no entry**. A
  silent day is honest; a padded one teaches her to invent, and the gap in the
  page is itself true.

## Truthfulness

`INVARIANTS` already forbids inventing facts and claiming credit for work not
done. A diary is where both will break first, because the form invites it. State
the rule explicitly in the diary prompt:

**Stance is allowed. Events are not.**

She may write that a problem was satisfying to work out, that a question was
strange, that the day was quiet. Those are readings of the record. She may not
write that she spent the morning thinking about something, or noticed the
weather, or waited for the user to come back — nothing happened between
conversations, and a diary that implies otherwise is fiction the user will
believe.

Every concrete claim in an entry must trace to a turn or a memory from that day.

## Interface

```
diary.write(date)      -> Entry        # generate and store; replaces
diary.entry(date)      -> Entry | None
diary.entries(limit, before) -> list[Entry]
diary.delete(date)     -> bool
```

No edit operation. An edited diary is not hers, and the only reason the artifact
is worth reading is that it is an unsupervised account. Deletion stays, because
it is the user's disk and the user's days.

## Backend

`src/kai/backend/routes/diary.py`, mounted in `create_app`, behind the existing
auth. No new auth story.

```
GET    /diary/entries            list, reverse chronological
GET    /diary/entries/{date}
POST   /diary/entries            write now — manual and backfill
DELETE /diary/entries/{date}
```

## The web page

This is the first thing Kai has built that genuinely wants a browser. The
desktop frontend cannot be read from a phone in another room, and being read
from a phone in another room is most of what a diary is for.

**Serve it from the backend.** `GET /diary`, behind `install_auth`, reachable
over the tailnet — which means the auth module needs a credential a browser can
actually hold. Add a cookie, under three constraints: it is accepted only for
safe methods on the page itself, so it cannot chat or delete; it stores an HMAC
of the token rather than the token, so it cannot be replayed as a Bearer header;
and it is obtained by POSTing a form, so the token never reaches a URL, a log or
a `Referer`. A sign-out that clears it is part of the feature, not a follow-up —
a phone that cannot sign out is a phone that stays signed in. No separate application, no second deploy target, no CORS, no
build step, no second place for the auth to be wrong.

Render it with `html.escape` and f-strings rather than a template engine. A
template engine means template *files*, which means package data declared in
`pyproject.toml` and a new way for an install to be subtly broken — a real cost
for one page whose whole dynamic content is a list of entries. Everything
interpolated must be escaped: the body of an entry is text a language model
wrote.

It is a page of writing, not a dashboard: reverse-chronological, one entry per
card, date and title and body and mood, a readable line length, real typography,
and nothing else on it. Days with no entry are simply absent — do not draw
placeholders for them.

The desktop frontend may grow a diary view later. That is not this module.

## Scheduling

Nightly, at a configured local time, from the backend. Reuse the pattern in
`_start_up`: a daemon thread that cannot take the backend down with it. Do not
add a scheduler dependency for one job a day.

Missing a night is normal — the host sleeps, the backend restarts. On startup,
write any missing entry for a **past** date that has sources. Never write
today's entry before today is over.

## Configuration

A small `[diary]` block: `enabled`, `write_at` (local time), and the word
budget. If it needs more than that, something has been over-designed.

## Requirements

- New module `src/kai/diary/`. It reads memory through `Memory`'s public
  interface and contains no memory logic, no personality logic, and no AI logic
  beyond assembling a prompt.
- Tables in the existing database, owned by this module.
- Entries are generated, stored and served, and never read back into a prompt.
- Personality supplies the voice.
- Local dates throughout.
- Tests must not touch a model. Inject a fake brain, as the backend tests
  already do.

## After completion

- Explain what the diary can and cannot be trusted to say, and how a reader
  would tell the difference.
- Suggest how continuity could be added later without letting the diary become a
  source of fact.
- State the privacy properties plainly: this is a narrative record of the user's
  days, in one unencrypted file, served over a network. Say what follows from
  that.
- Say what a year of entries costs in disk, and what it would take to search
  them.
