# Module 21 — Outbound Notification

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 17, 19 and 20. It needs something that
knows when to speak (tasks), something that can stop it (the stop switch), and
something worth speaking about (the checks). Built before those, it would have
been a `send()` with nothing to say.

---

Kai can notice a failure within a minute and has no way to tell anybody.

That is not hypothetical. On 2026-08-28 the model server went down after a
reboot and stayed down for **twenty-five hours**; the only reason it was found
was somebody logging in for an unrelated reason. The self-check now catches it
in under a minute — and writes it to a dashboard nobody is looking at.

## The question Modules 17 and 19 both refused

Both declined alerting in the same words: *deciding that something is worth
waking somebody for is a policy question this module does not have the standing
to answer.* That was right, and this module does not acquire that standing
either.

**Kai does not decide. The user writes a task that says when to speak.**

```
every 30 minutes -> self_check -> if anything failed -> notify
```

The trigger is a task, which the user created. The wording is in the task's own
arguments, which the user wrote. Kai fills in state. At no point does a model
judge whether something is worth interrupting a person for, because that
judgement is the part nobody should delegate.

## The rule that shapes everything else

**A model never composes an outbound message.**

This is not squeamishness. Module 18 established that text written by strangers
reaches the model, and Module 13 established that the model can drive actions. If
the model could also compose a message that arrives on the user's phone wearing
Kai's name, then a Discord message from anybody becomes a way to send the user a
convincing lie through a channel they trust. Phishing through the assistant is a
worse outcome than anything the inbound side risks, because the inbound side is
quoted and this would not be.

So `notify` is an **action, not a tool**. Actions are named in tasks that a
person wrote. Tools are things a model can ask for. The distinction already
exists (`specs/17-tasks.md`) and this is what it is for.

## Requirements

- Channels are pluggable, and the module never learns what any of them is.
- At least one channel that needs no external service, so the module is usable
  and testable without one.
- **Every send is recorded** before it is attempted, and its outcome after.
  "Did Kai tell me" must be answerable when the answer is "it tried and the
  network was down".
- **Rate limits.** A notification channel that can repeat is a channel that will,
  and the failure mode of an alerting system is being ignored.
- **Deduplication.** A check failing every thirty minutes is one problem, not
  forty-eight messages. The same notification within a window is suppressed and
  the suppression is recorded.
- **The emergency stop halts sending.** A halted Kai that keeps messaging is not
  halted.
- A channel that fails must not take down whatever asked. A missed notification
  is worse than nothing and much better than a crashed scheduler.

## What must not happen

- **No sending to anyone but the user.** Not replies, not third parties, not
  addresses that arrive in a payload. The destinations are configuration.
- **No model-composed bodies.** See above.
- **No outbound by default.** Every channel is off until configured, like
  `KAI_EVENT_PRODUCERS` and `KAI_SKILLS` before it.

## Deliberate non-goals

- **No inbound.** Replying to a notification is Module 18's side of the door and
  a much larger question.
- **No escalation policy.** No paging, no severities, no on-call. One person,
  one machine.
- **No templating language.** A format string with named fields is enough, and
  anything richer becomes a thing to debug at three in the morning.

## After completion

- State what Kai will send unprompted, and what it will not.
- Say what happens when a channel is down, and when the same thing fails
  repeatedly.
