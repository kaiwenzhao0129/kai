# Module 30 — Reliability / Recovery

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on everything before it, because it breaks
everything before it. It is the last module that adds no capability.

---

## The rule that shapes this module

`phase-3.md` says *"deliberately try to break it"*. **Nothing here breaks the
running system.** Every failure is induced against a fake or an in-memory store
inside the test suite, on a machine that is also serving a live `kai-backend`.
Pulling a real cable, stopping the real Ollama container or closing the real
database would be testing production, and the thing being tested is whether Kai
recovers — not whether the owner can.

So this module is a test file and the fixes it forces, and it adds no feature.

## What was already true

Eight of the nine failures the roadmap names recover correctly today, verified
by inducing each one rather than by reading the code:

| Failure | What happens | Verdict |
|---|---|---|
| the model goes offline | `503` with the reason | correct |
| the model times out | `504` | correct |
| the network disappears | same path as offline — the adapter raises | correct |
| a stream dies before the first token | `200`, then an SSE `error` frame | correct, and documented: the status line is already sent |
| a tool crashes | the manager wraps any unexpected exception as `ToolError`, and the loop reports it to the model and carries on | correct |
| a tool is called twice with the same arguments | the loop stops with `repeated_call`; the orchestrator deduplicates across steps too | correct |
| a routed node is unreachable | Module 22 falls back to the configured model and says so | correct |
| the GPU is unavailable | the model backend fails, which is the first row | correct |

`/health` returning `ok` while the model is down is **not** a defect. `system.py`
is explicit that `/health` is liveness and `/status` is *"whether the thing
actually works"* — and `/status` does report `brain_available: false`. Two
questions, two endpoints, both answering correctly.

Most of those have never had a test. Writing them down is half this module: a
property that holds by construction and by nobody's assertion is one a refactor
removes quietly.

## The one that does not recover

**When the memory database is unavailable, Kai stops answering.**

Induced: close the store under a live backend, then ask a question.

```
healthy turn:               200
after the database died:    500
answered anyway:            no - the request failed
```

The failure is in assembling context, before the model is ever called.
`ContextBuilder.recall()` reads memory, knowledge, unfinished runs, active plans
and inbound events, and `_assemble` reads the conversation history — six sources,
any of which taking the turn down with it.

That is the wrong dependency. **Kai's ability to answer a question does not
depend on its ability to remember the question**, and today it does. A person
whose disk filled up gets no assistant at all, rather than an assistant that
says it cannot remember anything just now.

The recording side is worse in a quieter way: the answer has already been
generated and paid for when `_record` runs, and a failure there throws it away.
Nobody is better off for that.

## What this module builds

**Context assembly and recording become best-effort, and say when they were.**

1. Each source in `ContextBuilder.recall()` is attempted independently. One that
   raises is logged and skipped; the others still contribute.
2. Reading conversation history is the same: a turn with no history is a worse
   answer, not a failed request.
3. Recording is the same: the answer is returned whether or not it could be
   saved.
4. **The degradation is reported, never silent.** The reply names what was
   unavailable, for the same reason `withheld` names tools that were not
   offered: an answer that is quietly missing its memory looks exactly like an
   answer from a system with nothing to remember.

### What must still fail loudly

The model. If the thing that produces the answer cannot be reached, there is no
answer, and `503` is the truth. Degrading is for the things that make an answer
*better*; it is not for the thing that makes an answer exist.

Writes keep failing loudly too. `POST /memory` exists to store something, and a
store that silently did not store is worse than an error — the same argument
Module 25 makes about a queued write that reports success.

## Requirements

- A failure in any one context source degrades that source only, and is logged
  with which one.
- Reading history, recalling, and recording all degrade; the model call does not.
- The reply carries what was degraded, as a list of source names.
- No endpoint whose purpose is to write starts swallowing write failures.
- Tests induce each of the nine failures and assert the recovery, including the
  eight that already work.
- No test touches the live service, the real database, the real Ollama container
  or the network.

## Non-goals

- **No retrying.** A store that is down stays down for this request; retrying
  inside a turn turns one slow answer into three.
- **No caching of what could not be read.** A stale memory presented as current
  is worse than a missing one.
- **No change to the model path, the permission gate, or the write policy.**
- **No new dependency, no new endpoint.**

## Tests

- The nine failures above, each induced, each asserting the recovery.
- Memory unavailable: the turn is answered, and the reply says memory was
  unavailable.
- Knowledge, events, runs or the planner unavailable: the turn is answered and
  the other sources still contribute.
- Recording unavailable: the answer is returned.
- The model unavailable: still `503`. Degrading must not have swallowed it.
- A healthy turn reports nothing degraded, so the field means something.
