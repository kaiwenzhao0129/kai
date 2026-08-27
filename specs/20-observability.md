# Module 20 — Observability & Self-Evaluation

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 13 and 19. There is no point tracing
work that cannot be run unattended, and no point recording actions that are not
already governed.

---

This is the module that makes Kai maintainable for years.

Kai should be able to answer, about itself:

> What did I do? Why? Which model did I use? Which tools did I call? How long
> did it take? Did it succeed? What failed?

Today it can answer roughly half of that, in three places that do not join up.

## What exists and must not be rebuilt

| where | answers |
|---|---|
| `/governance/audit` | which tools ran, when, allowed or refused, how long |
| `/runs` | what a plan was, its steps, what each concluded |
| `/nodes` | which machines answered, how fast, serving what |
| `/status` | a summary of the present tense |

## The gap

**Nothing joins them.** `docs/governance.md` states it plainly: an auditor
looking at a `write_file` in the log cannot tell which run asked for it. The
audit log records actions; the run records intentions; there is no key between
them.

**Nothing records generations.** Which model answered, how long it took, how
many tokens it cost — `Completion` carries all of it and every one is thrown
away. "Which model did I use" has no answer after the response is sent.

**Nothing tests behaviour.** 693 tests assert that the Python is correct. None
assert that *Kai* is correct — that recall still finds a stored fact, that the
personality still reaches the model, that a tool is still callable. Those break
when a model is swapped or a prompt is edited, and no unit test notices.

## Requirements

- One identifier that ties a tool call, a generation and a run together, and
  reaches code that never asked for it.
- A durable record per generation: model, node, duration, tokens, success.
- One view that assembles the present tense from the parts that already know it.
- Behavioural checks Kai can run against itself, each with a stated expectation
  and a pass or fail, recorded so a regression is visible as a change.

## The distinction that matters

A unit test asks *did this function behave*. An evaluation asks *did Kai
behave*. The second needs a live model, is slower, and can fail for reasons the
first cannot — a model swap, a prompt edit, an empty memory. Keep them apart:
evaluations must never run inside `pytest` by default.

## Deliberate non-goals

- **No metrics backend.** No Prometheus, no time-series database. A counter
  nobody reads is not observability.
- **No alerting.** Deciding that something is worth waking somebody for is a
  policy question this module does not have the standing to answer.
- **No sampling or retention policy.** Kai's scale is one person. If the tables
  ever grow enough to matter, that is a good problem and a later one.

## After completion

- State what still cannot be reconstructed.
- Say what an evaluation failing does and does not prove.
