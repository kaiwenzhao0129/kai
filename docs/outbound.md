# Outbound — Kai reaching you

**Module 21.** Spec: [`specs/21-outbound.md`](../specs/21-outbound.md).
Code: `src/kai/outbound/`, `src/kai/backend/routes/outbound.py`, and the
`notify` action in `src/kai/backend/actions.py`.

Kai has been able to detect its own failures since Module 20 and has had no way
to tell anybody. On 2026-08-28 the model server went down after a reboot and
stayed down for twenty-five hours; the only reason anybody noticed was somebody
logging in for an unrelated reason. The self-check now catches that in under a
minute — and, until this module, wrote it to a dashboard nobody was looking at.

## Kai does not decide what is worth saying

Modules 17, 19 and 20 each declined to build alerting, in the same words:
*deciding that something is worth waking somebody for is a policy question this
module does not have the standing to answer.* That was right, and naming a
module after the problem does not grant the standing.

So the decision lives where it already lived — in a task, which a person wrote:

```
every 30 minutes → self_check → anything failing? → notify
```

The trigger is a schedule somebody set. The wording is either a task's own
arguments or Kai's own source. No model is consulted about whether a thing is
worth interrupting a person for, because that is the judgement nobody should
hand over.

## The rule: a model never composes an outbound message

`notify` is an **action**, not a tool. A tool is something a model can ask for;
an action is something named in a task a person wrote. The distinction predates
this module ([`docs/tasks.md`](tasks.md)) and this is what it was for.

The reason is Module 18. Text written by strangers reaches the model, and after
Module 13 the model can cause actions to happen. If it could also write the
words that land on your phone under Kai's name, then any Discord message becomes
a way to send you a convincing lie through the one channel you have no reason to
doubt. Inbound text is quoted and flagged; a notification would not be. Phishing
through the assistant is a worse outcome than anything the inbound side risks.

Three things enforce it:

- `notify` is absent from the tool registry, and there is a test that says so.
- `POST /outbound/test` takes **no request body**. Its wording is a literal in
  the route file.
- The self-check notification is built from each check's `name` and `expected`,
  which are literals in `kai/observability/checks.py` — never from `observed`,
  which for `brain-answers` can contain the model's own reply. There is a test
  for that too.

## Channels

| name | needs | reaches |
|---|---|---|
| `log` | nothing | `journalctl -u kai-backend` |
| `ntfy` | a topic name | a phone, a desktop, a browser |
| `webhook` | a URL, and ideally a secret | any automation tool: n8n, Home Assistant, a desktop listener |

`log` exists so the module works and is testable without a service, and so a
notification that could not go anywhere else still leaves the text of what Kai
was trying to say somewhere a person will eventually read.

`ntfy` is the one that actually reaches you: HTTP and a topic name, no account
and no API key, and a server you can run yourself. That is why it is here rather
than mail, whose credentials Kai would have to hold in order to send anything.

Kai publishes JSON to the server root rather than plain text to `/{topic}`,
because the plain-text form carries the title in an HTTP header and headers are
ASCII. A title with an accent in it is not a bug worth having.

`webhook` POSTs `{"source": "kai", "title", "body", "sent_at"}` as UTF-8 JSON
and leaves what happens next to the receiver. With
`KAI_OUTBOUND_WEBHOOK_SECRET` set, each request carries
`X-Kai-Signature: sha256=<hex>`, an HMAC-SHA256 of the exact body bytes -
verify it on the receiving side, or the URL is the only thing standing between
the receiver and anybody who learns it. The wording rule above still holds:
the body is Kai's own text or a task's, never a generation.

**A channel that is named and not usable raises at startup.** `ntfy` with no
`KAI_NTFY_TOPIC` stops the backend rather than being quietly skipped — a
notification channel that silently does nothing is exactly the bug this module
exists to remove.

### What leaves the machine

Everything in the notification. On the public `ntfy.sh` the title and body of
every alert cross a third party's server, and **an ntfy topic is a password in
the shape of a URL**: anybody who knows it can read the topic and publish to it.
Choose one nobody would guess, or point `KAI_NTFY_SERVER` at your own.

## Configuration

```bash
KAI_OUTBOUND_CHANNELS=log,ntfy   # empty by default: Kai says nothing unprompted
KAI_NTFY_SERVER=https://ntfy.sh  # your own server keeps the text off ntfy.sh
KAI_NTFY_TOPIC=                  # required for ntfy; treat it as a secret
KAI_NTFY_TOKEN=                  # only for a server with access control
KAI_OUTBOUND_WEBHOOK_URL=        # required for webhook: http(s) URL to POST to
KAI_OUTBOUND_WEBHOOK_SECRET=     # signs each body (X-Kai-Signature); advised
KAI_OUTBOUND_PER_HOUR=20         # the failure mode of alerting is being ignored
KAI_OUTBOUND_DEDUP_MINUTES=60    # 0 disables suppression
```

Nothing is on by default, the same as `KAI_EVENT_PRODUCERS`. The inbound door is
shut until somebody opens it, and so is this one.

## What happens when a channel is down

Nothing else breaks. The delivery is recorded `failed` with what the channel
said, the send is not retried, and the task that asked either continues
(self-check) or is marked `failing` (an explicit `notify` task), which is visible
at `GET /tasks`.

There is no retry queue, and that is deliberate. The thing being reported is
usually still true in half an hour, so the next occurrence of the task *is* the
retry — and a queue of stale alerts delivered on reconnect is a worse artefact
than a gap.

## What happens when the same thing fails repeatedly

It is sent once and suppressed for `KAI_OUTBOUND_DEDUP_MINUTES`. Forty-eight
identical alerts a day and one alert repeated forty-eight times are the same
problem, and only one of them is visible if the suppressions are silent — so a
suppression is **recorded**, not dropped, and shows up in `GET /outbound`.

The default key is a fingerprint of the wording, which gives the case this was
built for a useful property: the self-check notification names the failing
checks, so the same failure continuing is suppressed, and a *second* check
starting to fail changes the body and gets through. Keying on the task instead
would have hidden it.

Deduplication measures from the last delivery that actually **reached** somebody
— never from a suppression. Otherwise each suppression would push the window
forward and silence a repeating alert for ever, which is precisely the case where
it most needs to get out again.

## Recovery

Kai told you every hour that a check was failing and said nothing at all when it
recovered. The only signal that a fault was over was the alerts stopping — which
is indistinguishable from the notifications having broken. An alerting channel
you cannot tell apart from a silent one is not much of a channel.

`outbound.resolve(prefix=...)` sends a recovery notice, and **only when
something is outstanding**. A system that greets you every thirty minutes to say
it is still fine is one you stop reading by the end of the day, which costs
exactly the alert this module exists to deliver.

A resolution's key is the alert's key plus `:resolved`, so the two are joinable
and "has this already been resolved" is a lookup rather than a flag somebody has
to remember to clear.

### Why a prefix, not a key

The thing being resolved may have changed while it was broken. The self-check
keys on *which* checks are failing, so one failure becoming two rewrites the key
from `self-check:brain-answers` to `self-check:brain-answers,memory-recall`.
What has to be resolved is whichever notification actually went out, so
`resolve` looks up the most recent delivered alert in the key family and answers
that one.

### Deduplication is resolution-aware

Two rules meet here, and the order matters.

A resolution is sent with deduplication **off**: its own guard is stronger and
more specific — it goes out only when it is newer than the alert it answers — and
the hour-long window would otherwise swallow the second recovery of a fault that
came back quickly.

And an alert that has since been **resolved** is no longer a duplicate. Once a
fault has been declared over, the same fault happening again is news rather than
more of the same. Without that, a flapping failure would hide behind the report
that it had stopped, for the rest of the window.

The ordinary case is unchanged: repeating something still true stays suppressed.

## Recorded before attempted

A row is written, then the send happens, then the row is settled. A store
written only on success cannot tell "Kai never tried" from "Kai tried and the
network was down", and the second is the more useful answer at the moment
somebody is asking why they were not told.

`GET /outbound` returns all of it, newest first: `sent`, `failed`, `suppressed`,
`refused`, and `pending` for a row written immediately before a crash.

## Endpoints

| | |
|---|---|
| `GET /outbound` | what Kai has tried to say, including what did not go |
| `GET /outbound/status` | whether Kai can reach you at all, and how |
| `POST /outbound/test` | send one notification with fixed wording |

`POST /outbound/test` is the only route in Kai that sends anything outward. It
exists because the first time you find out whether your topic is right should not
be the night something breaks. It takes no wording, and it is exempt from
deduplication — pressing it twice is asking twice.

## Turning it on

```bash
KAI_OUTBOUND_CHANNELS=ntfy
KAI_NTFY_TOPIC=some-long-unguessable-string
```

Then, once:

```bash
curl -X POST http://127.0.0.1:8765/outbound/test
```

The existing `self-check` task starts notifying with no further change. Its
`notify` argument defaults to on, so an installation that has been silently
detecting outages since Module 20 begins reporting them the moment a channel
exists — without anybody having to know the task needed editing. Set
`{"notify": false}` in its arguments to stop that.

## Deliberate non-goals

- **No inbound.** Replying to a notification is Module 18's side of the door and
  a much larger question.
- **No escalation policy.** No paging, no severities, no on-call rota. One
  person, one machine.
- **No reminders.** An unresolved fault is re-sent once a deduplication window,
  and never escalates for being old. Deciding that something has gone unfixed
  for too long is the policy question this module still does not answer.
- **No templating.** A task says what it says. Substituting state into a message
  is the beginning of a message a person did not write.
- **No retry queue.** See above; the next occurrence is the retry.
- **No sending to anyone but you.** Not replies, not third parties, not an
  address that arrived in a payload. Destinations are configuration.
