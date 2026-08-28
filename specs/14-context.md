# Module 14 — Context & Memory Intelligence

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 5, 13, 15 and 16. It assembles what
those hold; building it earlier would have meant assembling half of it.

---

Kai already has memory. This is not a second one. It is the thing that decides
**what goes in front of the model for this particular question**, out of
everything Kai now knows.

## What exists

`routes/chat.py::_prepare()` already assembles a prompt from the personality,
the last N turns, recalled memories and — since Module 15 — the knowledge
neighbourhood, and `brain/budget.py` trims it to fit. That is a context builder
in everything but name, living in a route handler.

## What is missing

**Task state never reaches the model.** A run can be sitting in
`awaiting_approval` with three writes queued, and asking Kai "what were we
doing?" gets a blank look. The orchestrator knows; the prompt does not.

**Every tool schema is sent on every call.** Measured against qwen3:14b, the
five built-ins cost ~415 real tokens per request. That was tolerable when there
were five. Module 16 means a skill can add ten more, and the cost is paid on
every turn of every agent loop whether the question is about files or not.

**Assembly lives in a route.** `_prepare` has grown a parameter per source and
is reachable only through `/chat`, so nothing else — a scheduled task, a run
step — gets the same context.

## Requirements

- One place that assembles context, callable from anywhere, not a route.
- Working memory: what Kai is in the middle of. Unfinished runs, active plans.
- Select tools by relevance rather than sending all of them.
- Selection must never be silent about what it withheld.
- Every source stays optional: context assembly with nothing wired must still
  produce a valid prompt.
- Order must not disturb the prompt cache — anything that varies per question
  sits behind everything stable (`Brain.build_messages`).

## The rule for tool selection

**Withholding a tool must not look like the tool not existing.** A model that
asks for something it was not offered gets an error it can act on; a model that
was never told a tool exists will simply not try. So selection is conservative
by construction: below a threshold nothing is withheld at all, and what is
dropped is logged.

This is the same principle as Module 12's router — deterministic rules, no
model in the loop deciding what the model gets to see.

## Deliberate non-goals

- **No summarising the conversation to fit.** Trimming drops whole turns and
  says so; a summary silently changes what was said, and the model cannot tell
  the difference.
- **No learned relevance.** Term overlap and explicit rules. A ranker trained
  on one person's traffic is a research project.
- **No new storage.** Everything assembled here already lives somewhere.

## After completion

- State what a model can now answer that it could not before.
- Say what selection can get wrong, and how you would notice.
