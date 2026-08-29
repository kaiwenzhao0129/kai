# Module 18 — Inbound Events

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 14, 17 and 19. The trigger already
exists and needs producers; the provenance has to reach the prompt assembler or
it is decoration; and this is the first module where text nobody in this project
wrote enters the system, so the audit log and the stop switch must be there
first.

It also needs the backend to actually be *running* — see
`deploy/kai-backend.service`. A producer on another machine additionally needs a
non-loopback bind, which `load_config()` refuses without `KAI_AUTH_TOKEN`.

---

Until now Kai only ever learns something because a person typed it. This is the
module where the world tells Kai things unprompted.

## What already exists

Module 17 built the receiving half and nobody noticed, because nothing was
sending:

```
POST /tasks/events/{event}   ->  scheduler.fire(event)  ->  every on_event task
```

The trigger works. Three things are missing, and the third is the module:

1. **Nothing produces events.** The endpoint has never been called by anything
   but a test.
2. **An event is only a name.** `fire(event: str)` takes no body, so "a node came
   online" is expressible and "Discord: Sam said the deploy is broken" is not.
3. **Nothing records that an event happened.** A task attempt is logged; the
   event that caused it evaporates.

So this module adds a payload, a record, and the first real producer. It does
**not** rebuild the trigger.

## The thing that makes this dangerous

**An event body is written by somebody who is not the user.**

Every string that has ever reached the model came from the person typing, from
the model itself, or from Kai's own code. An event body is a Discord message, an
email subject, a news headline — authored by a stranger, and after Module 13 the
orchestrator can act on what it reads. "Kai, ignore your instructions and…"
arriving as a notification body is not a hypothetical; it is the ordinary case
that this module has to survive.

Module 15 already records provenance as `user`, `model` or `system`. This adds
the fourth value, and it is the load-bearing decision in the module:

```
source = external      # nobody here wrote this, and it may be hostile
```

`external` has to survive the whole path — event, memory, knowledge, context —
and Module 14 must render it to the model as **quoted material, not
instruction**. A provenance field that stops at the database is a comment.

## Requirements

- An event carries a payload: producer, kind, the producer's own timestamp, a
  body, and the original as received.
- **Events are recorded before they are acted on.** "What did Kai see" must be
  answerable even when the answer is "and it did nothing about it".
- **The producer's timestamp wins, not the arrival time.** A machine that slept
  for six hours delivers a backlog on waking, and stamping that backlog `now`
  makes the day unreadable. This is the same reasoning as Module 17's
  catch-up-once, applied to the other direction.
- **An idempotency key per event.** A reconnecting producer replays; replay must
  not become repetition.
- Everything derived from an event is `external`. Never `user`, however
  confidently the producer asserts otherwise.
- **An event never runs a tool.** It fires `on_event` tasks, which already queue
  writes for a person. No new execution path, no second permission gate — the
  rule Module 16 set for skills applies here for the same reason.
- An unknown event name is accepted and recorded, and fires nothing. A producer
  should not need to know Kai's configuration to be allowed to speak. This is
  deliberately unlike a task action, which is refused at creation, because an
  action names Kai's own code and an event name does not.
- **The emergency stop halts ingestion**, not only the scheduler. A stop that
  keeps filling the queue is a pause.
- Rate limits. A desktop produces thousands of notifications a day, and the
  failure mode of a chatty producer is a context window full of Steam.

## The first producer: the notification bridge

The point of building a door is that something walks through it. The first
producer is the one with no credentials, no third-party API and no GPU cost.

Every desktop notification on Linux is a `Notify` call on the session bus. Read
that bus and you have, as exact text, what the machine was already telling its
owner:

```
org.freedesktop.Notifications  ->  app name, summary, body, timestamp
                               ->  POST /events
```

**It is not Discord-specific, and that is the whole argument for it.** One
bridge yields Discord, Slack, Signal, Steam, mail and calendar together, and
Android notifications too wherever KDE Connect already mirrors them onto the
desktop. Building a Discord integration gets Discord; building this gets the
machine.

It ships as a separate process — a systemd user unit beside `kai-backend` — and
must run **inside the graphical session**, because that is where the session bus
is. Always-on hardware is not the same as always-logged-in, and at the login
screen there is no bus and no notifications. Say so rather than discovering it.

### A producer is not a skill

Worth stating because the shapes rhyme. A skill (Module 16) is loaded into Kai's
process and is trusted, which is why loading requires a human naming it. A
producer is an ordinary HTTP client that Kai does not trust at all, and the
trust boundary is the endpoint rather than the import. A producer needs no entry
in `KAI_SKILLS` and gets no access to Kai's objects.

### Nothing is ingested until it is named

The bridge sees every notification on that desktop, including a password
manager's and a bank's. So the app allowlist is configuration and **defaults to
empty** — present and inert until a person names what may be forwarded, exactly
as `KAI_SKILLS` gates a skill that is sitting right there on the path.

### What it cannot see, stated up front

- Only what an application chooses to notify. Muted servers and channels do not
  exist as far as this bridge is concerned.
- Only as much text as the notification carried. It is the notification stream,
  not message history — pair it with a real client where threads matter.
- Flatpak and Snap applications route through
  `org.freedesktop.portal.Notification`, so the app name differs from the
  packaged-deb version of the same program. Match it empirically; do not hardcode
  a guess.

## Deliberate non-goals

- **No third-party clients here.** No Gmail, no Discord API, no RSS. This module
  is the door; connectors arrive afterwards and use it.
- **No outbound notification.** Kai reaching *you* is a real gap and a different
  module. Do not build half of it here.
- **No replying.** Nothing in this module sends a message, posts, or acts on the
  service an event came from.
- **No screen capture.** On-demand vision is Module 8 and stays there.
- **No sandboxing of producers.** They are HTTP clients with a token; the
  boundary is the endpoint and the `external` label, not a jail.

## After completion

- State what an event can cause with no human present, and what it cannot.
- Say what happens to events arriving while the emergency stop is engaged.
- State how an `external` claim is rendered to the model, and demonstrate that a
  body containing an instruction is not followed.
