# Context

Module 14. What goes in front of the model for this particular question.

Specification: [`specs/14-context.md`](../specs/14-context.md).

## Not a second memory

Memory decides what is worth keeping. Knowledge decides what is true. This
decides what, out of everything Kai now holds, is worth *this* prompt's tokens.

It used to be `_prepare()` inside the chat route, which meant a scheduled task
or a run step got none of it. Now it is `backend/context.py` and callable from
anywhere.

## Kai knows what day it is

The system prompt carries one standing line: today's date. Added 2026-09-08,
because it was not there and it showed. Asked what it had written in its diary
"on the 6th", Kai answered about *October* 6th and said there was no entry —
while the entry for 6 September existed, as the very next question printed in
full. Nothing anywhere told the model the date: not the personality, not this
module, not `Brain.build_messages`. Every relative reference was a guess, and
the diary is simply where the guess is visibly wrong.

**A date, never a clock**, and that is the whole reason it may sit in front of
the conversation. The cached prompt prefix survives only while it is unchanged,
so a value that varied every turn would cost a full prompt evaluation every
turn — the exact cost this module's ordering exists to avoid. A date varies once
a day, so a conversation pays it at most once, at midnight. There is a test that
a morning and an evening on the same day produce the same string, and another
that the system prompt still repeats byte-identically across turns.

It is computed per request. Baking it into the brain's system prompt at
construction is the obvious wrong fix: a backend up for a week would still say
Monday.

It is added on the **chat** path only. The diary writer is deliberately not
told what today is — it writes about a specific past day, and `catch_up` walks
backwards through them.

## The clock, the place, the diary and the owner (2026-09-29)

`Grounding` adds four things to the **per-turn block**, which sits behind the
history, so none of them costs the cached prefix anything:

- **The clock**, first: `Right now: Tuesday 29 September 2026, 10:27 (morning),
  in San Diego, CA.` - the word too, because told only "13:57" she once asked
  how the morning had gone. The system prompt still has the date only, for the reason above;
  the clock lives here, where the block is re-read every turn anyway.
  `KAI_LOCATION` sets the place, and empty leaves it out.
- **Pinned knowledge**, after Kai's condition: the entities named in
  `KAI_KNOWLEDGE_PINNED` (comma-separated), rendered every turn whether or not
  the message names them - the owner, above all. `Knowledge.pinned` prints an
  entity's note and attributes as well as its links, since a profile is mostly
  note. The same entity is not repeated by the ordinary knowledge lookup.
- **Her diary**, near the end: the newest entry if it is at most `DIARY_DAYS`
  (2) days old, trimmed to `DIARY_CHARS` (700). Like her mood, it is her own
  state, so it is not gated on `recall`.

A builder without a `Grounding` (the tests, tool selection) leaves all of it out.

## Three kinds of claim, kept apart

```
Things you remember about this user. Use them when relevant; do not mention this list.
- (fact) Venus is noisy at night

What you know about the things mentioned, as facts rather than recollections:
Venus (machine): the always-on runtime
- Venus runs Ollama

What you are in the middle of:
- run #1 (tidy the media library) is waiting for you to approve 3 change(s)
- plan #2 (prepare for the move) is at 1/4, next: book a van
```

A memory is something that was **said**. A relation is something Kai holds to be
**true** and can name a source for. Working memory is what is **unfinished** —
and the only one of the three with something waiting on you.

Blurring them invites the model to treat a remembered offhand remark as an
established fact, which is why they get separate preambles rather than one list.

## Working memory

The gap this module was written for. Before it, a run could sit in
`awaiting_approval` with writes queued while the model had no idea. Asked *what
were we doing?* against the live model:

**Before**

> We were having a conversation about what we were doing. Would you like to
> continue with something specific?

**After**

> We were running a task to read the .txt files in the specified directory and
> write a summary of them in the INVENTORY.txt file. The system is waiting for
> your approval to proceed with this action.

The orchestrator always knew. The prompt did not.

Deliberately terse — status, not history. Enough for the model to refer to and
for you to be reminded, not a transcript.

## Tool selection

Every tool schema used to go out on every call. Measured against `qwen3:14b`,
the five built-ins cost ~415 real tokens. That was fine at five. Module 16 means
a skill can add ten more, and **schemas are re-sent on every iteration of an
agent loop**, not once per request — so a five-step run pays for the whole
registry twenty times over.

With fifteen tools registered and a file-shaped question:

```
registry: 15 tools  -> 1517 est tokens
selected:  3 tools  ->  416 est tokens
saved per model call: ~1101 tokens
```

Term overlap against each tool's name and description, with crude stemming so
`files` finds `read_file`. No model in the loop deciding what the model gets to
see — the same principle as [the router](router.md).

### The rule that shapes it

**Withholding a tool must not look like the tool not existing.**

A model that asks for something it was not offered gets an error it can act on.
A model never told the tool exists simply does not try, and nothing anywhere
records that it would have. That asymmetry is why selection is conservative by
construction:

- Under 8 tools, **nothing is withheld at all**. Choosing among five saves a
  couple of hundred tokens and introduces a way for Kai to be unable to do
  something it can do.
- A prompt matching **nothing** falls back to offering everything, capped.
  Offering nothing would tell the model it has no tools, which is a different
  and worse claim.
- Whatever is dropped is **logged and returned** as `withheld`, so "why didn't
  Kai use that?" has an answer.

### What selection can get wrong, and how you would notice

It can withhold a tool the question needed, when the question does not share
vocabulary with the tool's description — "tidy up in here" names nothing. The
symptom is Kai saying it cannot do something it can, and the evidence is
`withheld` on the outcome and the `offering N of M tools` line in the log.

The mitigation is not cleverness, it is the thresholds above: the fallback path
means a vague question gets *everything*, and it is only a specific question
that narrows. A question specific enough to score badly against the right tool
is the residual risk, and it is why the withheld list is reported rather than
dropped on the floor.

## Order is not cosmetic

Everything that varies per question sits **behind** everything stable. The
system prompt and personality are identical turn after turn, so a server caching
prompt prefixes can skip re-evaluating them; slipping today's recall in front
invalidates that cache every single turn. `Brain.build_messages` documents the
mechanism; this is the module that has to respect it.

## Limits

| | |
|---|---|
| conversation turns read | 20 |
| memories recalled | 5 |
| knowledge depth | 1 hop |
| runs and plans surfaced | 5 each |
| selection threshold | 8 tools |
| tools offered at once | 12 |

The turn count is a cheap first bound, not the real one — the brain measures the
assembled prompt and trims ([`brain.md`](brain.md)). This decides how much is
worth reading from the database; the brain decides how much fits.

## Not done here

- **No summarising to fit.** Trimming drops whole turns and says so; a summary
  silently changes what was said and the model cannot tell.
- **No learned relevance.** Term overlap and thresholds. A ranker trained on one
  person's traffic is a research project.
- **No new storage.** Everything assembled here already lives somewhere else.
