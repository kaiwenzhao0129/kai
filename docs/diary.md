# Diary

Once a day Kai writes a short first-person account of the day, in the voice the
personality module already renders, and you read it in a browser at `/diary`.

```
GET /diary                    the page
GET /diary/entries            newest first, ?limit= &before=
GET /diary/entries/2026-08-22 one day
POST /diary/entries           write now; body {"date": "..."} or {} for yesterday
DELETE /diary/entries/...     forget a day

GET  /login                   the sign-in form (only when a token is set)
POST /login                   token in, cookie out
POST /logout                  discard the cookie
```

## A third memory surface, not a fourth store

Kai already keeps two records. The diary is a third, and the difference is the
reason it is a module rather than a memory kind.

| | holds | written for | read by |
|---|---|---|---|
| `turns` | verbatim messages | context | the model |
| `memories` | facts, deduplicated, subject-tagged, third person | retrieval | the model |
| `diary_entries` | one narrative account per day, first person | reading | **you** |

Memory is terse because something has to fit it into a prompt. A diary is
narrative because someone has to want to read it. Those are opposite pressures,
so they are opposite tables.

## The diary is never read back

**No entry ever re-enters a prompt.** `Diary` has no `search`, no `recall` and
no `context_for`, and `tests/test_diary.py` asserts their absence rather than
assuming it.

This is the constraint the module is built around. Every other text in Kai is
checked by something: a memory was written on purpose, a turn is a verbatim
record, a summary can be compared against the conversation it came from. A
diary entry is the only prose in the system that nothing verifies. Read it back
as fact and a small embellishment on Monday becomes Tuesday's premise — in the
one store you read for pleasure rather than audit, so you would not catch it.

Continuity — feeding yesterday's entry back so the writing has a thread — is a
reasonable thing to want and is deliberately not built. If it is ever added, an
entry must enter the prompt labelled as *what Kai wrote*, never as what
happened.

## Stance is allowed, events are not

The prompt in `kai/diary/prompt.py` spends most of its length on one rule.

She may write that a problem was satisfying to work out, that a question was
strange, that the day was quiet. Those are readings of the record, and they are
the only reason anyone would read this rather than the transcript.

She may not write that she spent the morning thinking about something, that she
looked forward to a reply, or that she noticed the weather. Nothing happens
between conversations. A diary that implies otherwise is fiction you will
believe, because it arrives in the same voice as the true parts and there is
nothing to check it against.

`INVARIANTS` in the personality module already forbids inventing facts. The
diary restates it because this is the form that invites the violation: "it was
a quiet morning" is the easiest sentence in the world to write and there is no
morning.

**What you can trust an entry to say.** Every concrete claim should trace to a
turn or a memory from that day, and the material it was written from is still
in the database — `GET /memory/conversations/{id}/turns` is the audit trail. The
interpretation is the model's and is worth exactly what a 14B model's
interpretation is worth. The `model` and `personality_hash` fields travel with
each entry so you know which Kai wrote it.

## Empty days get no entry

A day with no turns and no new memories produces nothing — `write()` returns
`None` before the model is called. The alternative is an entry manufactured
from an empty record, which is precisely the habit the prompt forbids, and the
gap in the page is itself true.

## Local dates

`entry_date` is a **local** calendar date. The entry for the 3rd should not open
with something said at five in the afternoon on the 2nd because that was
midnight in UTC.

`Diary.window()` converts both ends of the day separately rather than adding 24
hours, so the two days a year that are 23 or 25 hours long are still one day
each.

## Where the rows live

In `memory.db`, beside the memories and the plans. The planner set this
precedent and the reason is the same: Kai's state stays one file, so backing it
up remains a single `cp` — which matters more here, not less, given backups are
declined for this deployment.

The diary owns its tables through its own connection and its own `SCHEMA`.
`PRAGMA user_version` belongs to `kai.memory.store` and is not touched, again
following the planner: a second writer bumping a version another module owns is
how two modules end up disagreeing about what a number means.

## What it costs

One completion per finished day against a resident model — under a second of
GPU time at 65 tok/s, and free in every sense that matters on this host.

An entry is around 400 words, so roughly 2.5 KB of text plus a little overhead.
A year is under 1 MB. There is no scenario in which the diary is what fills
the disk.

Searching a year of them is not implemented and would not need much: the
entries are already in SQLite next to an FTS5 table, so a `diary_fts` mirroring
`memories_fts` is a schema change and a query. It is left out because searching
your own diary is a different feature from reading it, and nothing has asked
for it yet.

## Scheduling

A daemon thread in the backend, waking at `KAI_DIARY_WRITE_AT` (default 00:30
local) and writing the day that just finished. Not a scheduler dependency: one
job a day does not justify a library, and the thread follows `_start_up` in
`app.py` — nothing in it can take the backend down.

It sleeps to a wall-clock time rather than looping on an interval, so a host
that suspends for six hours wakes and writes what it owes instead of drifting
six hours later each time.

Missing a night is normal. On startup and after every run, `catch_up()` writes
any finished day in the last week that has material and no entry. A day whose
write fails — the model unreachable, usually — stays owed and is retried.

**The scheduler never writes today.** Today is still happening, and an account
of a morning presented as an account of a day is exactly the untruth this module
exists to prevent. `POST /diary/entries` with an explicit date will do it
anyway, because that is an experiment someone chose to run; tonight's run
overwrites it.

## No edit

There is `delete`, and there is no `edit`. An edited diary is not hers, and the
only reason the artifact is worth reading is that it is an unsupervised account.
Deletion stays, because it is your disk and your days.

## Reading it on a phone

A header is unreachable from a browser. Nobody can type `Authorization: Bearer`
into a phone, so until there was a cookie, the deployment that most wants this
page — bound to the tailnet, and therefore *required* by `load_config` to carry
a token — was the one deployment that could not open it.

Visit `/diary`, get bounced to `/login`, paste the token once, read the diary.
The cookie lasts thirty days.

Three properties make this a smaller thing than "the token in a cookie", and
they are worth knowing because they are what you are relying on if a phone is
lost.

**The cookie only reads the diary.** `AuthMiddleware` checks the path and the
method before it looks at the value: `COOKIE_PATHS` is exactly `/diary`, and
`SAFE_METHODS` is `GET` and `HEAD`. So a stolen cookie reads entries and cannot
chat, run a tool, search memory, write a day or delete one. Header auth is
unchanged and still opens everything — the cookie is an addition, and a
deliberately weaker one.

**The cookie is not the token.** It holds `HMAC-SHA256(token, "kai-diary-cookie-v1")`,
so the value sitting in the phone's cookie jar cannot be replayed as a Bearer
header. Derived rather than random because that needs no session table and
survives a restart, which is state a single-user assistant should not have to
keep.

**The token never reaches a URL.** It is posted in a form body. A `?token=`
link would land in the access log, the browser history, and any `Referer` the
page ever sent — and would be the obvious way to build this wrongly.

Changing `COOKIE_LABEL` in `kai/backend/auth.py` invalidates every cookie ever
issued. That is the sign-out-everywhere switch, for the phone you cannot get
back.

## Privacy

This is the most sensitive file Kai writes, and it is worth being plain about
why. The memories are facts about you; the diary is a narrative record of your
days, in continuous prose, organised by date — which is to say it is the
artifact best suited to being read by someone who is not you.

- It lives in `memory.db`, unencrypted, mode `0600`.
- `/diary` is served by the backend and covered by `KAI_AUTH_TOKEN` when one is
  set, and by nothing when one is not. The default bind is loopback, so on the
  default configuration the page is reachable only from the host.
- A signed-in browser holds a thirty-day cookie that reads the diary. That is a
  real key to the most personal thing here, sitting on a phone — see above for
  what it can and cannot do, and how to revoke it.
- Nothing leaves the machine. The writing happens on the local model.
- `KAI_DIARY_ENABLED=false` stops new entries. It does not hide existing ones —
  turning off a diary is not the same as deleting one, and conflating the two
  would be a surprise in the wrong direction.

## Known gaps

- **No rate limit on `/login`.** The token is at least sixteen urlsafe
  characters, so guessing is not a strategy, and the comparison is constant
  time. But nothing slows an attacker down, and nothing tells you they tried
  beyond a line in the log. Worth revisiting if the backend is ever exposed
  beyond a tailnet.
- **No search**, as above.
- **No entry is written for today**, by design, so the diary is always at least
  one day behind. If you want to read about today, read the conversation.
- **The desktop frontend has no diary view.** The page is the surface.
