# Module 32 — The Console

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 13, 19 and 20 — a run that queues
writes, a governor that can stop, and a recorder that knows what happened. All
built. It needs no new infrastructure.

---

## Reopening a frozen sequence, deliberately

`docs/architecture.md` says the module sequence is finished and a new
`specs/NN-*.md` needs an argument that nothing existing can hold the
responsibility. This is that argument, stated rather than skipped.

Kai has three hand-rolled HTML surfaces — the device view, the diary, the login
form — and no module owns "what a person looks at". Each grew inside the module
whose data it showed, which was right for one page each and does not extend to a
fourth. So: one module owns the browser surface, and the existing three stay
where they are until there is a reason to move them.

## The problem this module exists for

**v1's central safety property has no humane interface.**

The trade was kept deliberately twice — the agent loop runs READ tools and every
write stops for a person. `docs/planner.md` argues it survives a twelve-step plan
because a run collects its writes and asks once: *"fourteen deletions should cost
one decision, not fourteen, and a person deciding needs to see all fourteen at
once to notice that the thirteenth is wrong."*

That person cannot see them. Answering a batch today means reading
`GET /runs/{id}`, finding the proposal ids in the JSON, and hand-writing:

```
POST /runs/{id}/approve   {"approved": [3, 5, 6]}
```

A safety model that is this awkward to exercise is under constant pressure to be
switched off, and the pressure comes from friction rather than from anybody
disagreeing with it. **Making approval practical is a safety feature, not a
convenience.**

The rest — what Kai is doing, what it did, whether anything is failing — is
already assembled. `GET /observability` is documented as *"Everything, in one
place"* and returns a `Dashboard` model. The assembly is done; nothing renders
it.

## What this module builds

**`GET /console`: one page that shows what is waiting for you, and lets you
answer it.**

Sections, in the order a person needs them:

1. **Waiting for you.** Every run awaiting approval, its goal, and each queued
   write: the tool, the summary the manager wrote, what it would change, and
   which other queued writes aim at the same thing. Choose which may proceed;
   anything not chosen is refused, because a batch is answered once and in full.
2. **In flight.** Runs working, plans with a next step, and the device's current
   activity.
3. **Health.** The stop switch, failing checks and when they last ran, nodes and
   their latency, calls in the last minute.

### Server-rendered, and no build step

f-strings and `html.escape`, following `device_page.py` and `diary/page.py`,
which say why: *"no template engine, because a template engine means template
files, package data in `pyproject.toml`, and a second way for an install to be
subtly broken."* The same argument rules out a JavaScript framework, an npm
build, and a second deployable artefact.

### The console is a client, not a second implementation

Approval goes through `POST /runs/{id}/approve` — the endpoint that already
exists, reaching the orchestrator that already enforces everything. **No second
path to a write.** A page that approved writes by calling the store directly
would be exactly the "second front door" `skills` was careful not to build.

## Authentication, which is the hard part

The diary cookie exists because *"a header is unreachable from a phone"*, and it
is deliberately tiny: scoped to the path `/diary`, `GET` and `HEAD` only, so
*"a stolen cookie reads entries and cannot chat, execute a tool, write a memory
or delete a day."*

Approving a write is the most dangerous action in the system. So:

- **Viewing the console accepts the cookie.** `/console` joins `COOKIE_PATHS`
  for safe methods only. This is a real widening and it is bounded and stated: a
  stolen cookie can now *see* what Kai is doing and what it wants to change. It
  still cannot approve any of it.
- **Approving requires the token itself.** The page holds it for the session
  only — the browser sends `Authorization: Bearer` on the approval request and
  nothing persists it. The cookie remains a strictly smaller credential, which
  is the property that made introducing it defensible.

So the console degrades honestly: **with a cookie you can read it; to act you
must present the real credential.** That asymmetry is the design, not a
limitation of it.

### What the console must not show

Memory contents, knowledge, diary entries and conversation transcripts. The
widening above is only defensible while what it exposes is *status and pending
actions*. A console that also rendered what Kai remembers would make the cookie
a general-purpose read credential, and the argument for scoping it would be gone.

## Requirements

- `GET /console`, server-rendered, no build step, no new dependency.
- Runs awaiting approval, each queued write shown with tool, summary, target and
  conflicts, and a way to choose which proceed.
- Approval posts to `POST /runs/{id}/approve` with the token as a header, and
  reports the outcome without a full reload of state the server already sent.
- In-flight runs, plans with a next step, and device activity.
- Stop switch, failing checks with when they last ran, nodes, calls per minute.
- `/console` added to `COOKIE_PATHS` for safe methods only. Nothing else about
  the cookie changes.
- The page renders when the model is down, when a store is unavailable, and when
  there is nothing waiting. An empty console says so rather than looking broken.
- No memory, knowledge, diary or conversation content.

## Non-goals

- **Not a chat client.** `kai-desktop` is that, and a second one is a second
  thing to keep working. The console is for watching and deciding.
- **No second approval path**, no direct store access, no new credential.
- **No moving the existing three pages** into this module yet. They work.
- **No JavaScript framework, no build step, no npm.**
- **No writes other than answering a run.** Not cancelling tasks, not editing
  personality, not engaging the stop switch — each is a decision that deserves
  its own argument, and a console that accumulated buttons would become the
  general-purpose write surface the cookie scoping exists to prevent.

## Tests

- The page renders with nothing waiting, and says so.
- A run awaiting approval appears with each queued write, its summary and target.
- Conflicting writes are shown as conflicting.
- Approval reaches `orchestrator.approve` with exactly the chosen ids.
- A `GET` with only the cookie renders; a `POST` with only the cookie is refused.
- The page renders when the recorder, the planner or the runs store raises.
- No memory, knowledge or diary content appears in the rendered HTML.
