# Governance

Module 19. The ceilings on what Kai may do, and the record of what it did.

Specification: [`specs/19-governance.md`](../specs/19-governance.md).

## What it does not change

The permission model is Module 6's and is untouched:

| level | rule |
|---|---|
| `READ` | observes only, runs freely |
| `WRITE` | changes something recoverable, requires confirmation |
| `DANGEROUS` | destructive or outward-facing, confirmation **and** an allowlist |

**No new tier was added.** A "low-risk write" level that runs unconfirmed was
considered and rejected: the guarantee is worth more as one sentence than as a
sentence with exceptions.

> No text the model read can cause a write.

Governance sits *outside* that. It can refuse something the permission model
would have allowed. It can never allow something the permission model refused —
a policy layer that could only say yes would be decoration.

## The stop switch

```bash
curl -X POST localhost:8000/governance/stop -d '{"reason": "something looks wrong"}'
curl -X POST localhost:8000/governance/resume
```

Two properties matter.

**It survives a restart.** A stop undone by a crash is not a stop. It is a row
in SQLite, not a flag in memory, so a halted Kai comes back halted.

**It refuses `READ` too.** An emergency stop means *do nothing*. A halt with
exceptions is a halt somebody has to reason about at exactly the moment they
have no attention to spare. If you need to inspect, resume deliberately.

Exercised against a live run: a plan with two writes queued for approval was
halted mid-flight, the approval was refused, the file was never created, a plain
`read_file` was refused too, and after `resume` the same approval went through
untouched — because a policy refusal never spends the confirmation token.

## The execution ceiling, and what it cannot do

Each tool call gets a wall clock, 30 s by default. When it expires the caller is
released and the attempt is logged.

**It does not stop the tool.** Python cannot kill a thread. A tool that hangs
keeps its thread and whatever it was holding — a socket, a file handle, a lock —
for as long as it likes. The only guarantee is that the *caller* stops waiting.

That is still worth a great deal: inside an agent loop a hung tool used to hang
the entire run, and now it costs one step. But a machine slowly filling with
stuck threads is a real outcome, and the honest statement is that this bounds
**latency, not resources**.

The worker pool is deliberately unbounded for the same reason. A fixed pool
would let one hung tool block the next caller, which is the failure the timeout
exists to prevent.

A timeout is logged as `timed_out`, not as a failure, with `ok = null`. "We
stopped waiting" and "it failed" are different facts and only one of them is
known.

## Rate limits

| ceiling | default |
|---|---|
| calls per minute, overall | 60 |
| calls per minute, one tool | 30 |

Two ceilings because a loop hammering one tool can stay well inside a global
budget while doing a great deal of damage to one thing.

**Refusals count toward the window.** A caller that reset its own budget by
being refused could hammer a limit forever.

## The audit log

Append-only. Every tool decision, durable, newest first:

```
allowed   write_file       write  ok=True     1ms
allowed   write_file       write  ok=True     1ms
refused   read_file        read   ok=False      -   stopped: live test of the kill switch
refused   write_file       write  ok=False      -   stopped: live test of the kill switch
allowed   read_file        read   ok=True      0ms
allowed   list_directory   read   ok=True      2ms
```

```bash
curl localhost:8000/governance/audit
curl 'localhost:8000/governance/audit?outcome=refused'
curl 'localhost:8000/governance/audit?tool=write_file'
```

**Refusals are recorded as carefully as successes.** A denied action is the most
interesting line in an audit log, and a log that only records what worked
answers the least useful half of the question.

There is no update and no delete — not because SQLite would stop anyone, but
because nothing in Kai has a method to reach for. An entry that can be rewritten
after the fact is a story rather than a record, and the only thing worse than no
log is a log that is trusted and wrong. A test asserts the `Store` interface has
no such method, so adding one is a deliberate act rather than an accident.

### What an auditor could reconstruct, and what they could not

**Could:** every tool that ran or was refused, when, at what permission level,
whether it succeeded, how long it took, a human-readable summary of its
arguments, and why anything was refused.

**Could not:** what Kai was *trying to achieve*. The log records actions, not
intentions — the goal, the plan and the reasoning live in the run
(`docs/orchestrator.md`), and nothing currently joins the two. An auditor
looking at `write_file` in the log cannot tell which run asked for it.

That join is the obvious next improvement and is deliberately not here: it means
threading a correlation id through the tool manager, which is Module 20's
concern rather than this one's.

**Also could not:** replay anything. Arguments are stored as the summary string
shown to a human at confirmation time, not as the original mapping. An audit log
that can be fed back into a tool is a source of commands, and a log should not
be one.

## Limits and current load

```bash
curl localhost:8000/governance
```

`/status` also carries `stopped` and `calls_last_minute`, because that is where
people already look.

## Configuration

Governance is on whenever the backend builds its own tool manager. Constructing
a `ToolManager` without a governor still works and governs nothing — that is
what every caller did before this module and is still right for a test.

## Known wrinkles

- **A refusal logs twice.** The governor logs it at `WARNING` with context, and
  the backend's generic error handler logs it again at `ERROR` because the
  status is 503. A deliberate halt is not an error, and a stopped Kai being
  retried in a loop will fill the error log with a system behaving correctly.
  The handler's `level = ERROR if status >= 500` rule is reasonable everywhere
  else, so fixing this means giving `STATUS_MAP` a log level, which is a Module
  2 change.
- **Nothing bounds total time across a run.** Each *call* has a ceiling; a run
  of twenty steps that each take 29 s does not.

## What this deliberately does not do

- **No sandboxing.** Confining a tool is an operating-system job and a much
  larger one. `KAI_TOOLS_ALLOWED_PATHS` remains the containment.
- **No alerting.** Noticing something in the log is Module 20 and telling
  somebody is Module 21 ([`docs/outbound.md`](outbound.md)). What this module
  does contribute is a veto: the stop switch refuses outbound sends, because a
  halted Kai that keeps messaging is not halted.
