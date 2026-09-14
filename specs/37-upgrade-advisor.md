# Module 37 — The Upgrade Advisor

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Module 36 (self-critique) for its raw material
and Module 24 (the interface) for a routed model call. Both built.

---

## The problem this exists for

`specs/phase-4.md` §14 produces facts:

```
brain-answers failed 62 of the last 100 runs
```

That is a measurement, and it is not advice. §15 wants the sentence after it —
*"I noticed something"* — and that sentence needs the rest of the system in
view: which machines exist, which models they hold, what is turned off and why.

## Where this sits, exactly

§16 draws the loop and the line through it:

```
detect → analyse → recommend → explain → ask Kaiwen → approve
       → backup → sandbox → test → deploy → monitor → roll back

Never:  Kai thinks something is better → Kai changes itself
```

This is **`analyse → recommend → explain`** and it stops dead at *ask Kaiwen*.
A `Recommendation` carries `concern`, `subject`, `recommendation`, `because` —
**no id, no token, no endpoint.** There is nothing in the reply to press, and a
test asserts the field set so that adding one has to be deliberate.

## Three rules, because this is the risky one

This is the first thing in Kai that puts Kai's own findings into a model and
reads the answer back as though it meant something. A model asked *"how could
this system be better"* will happily invent a machine you do not own.

1. **Every recommendation cites a finding.** No finding, no recommendation —
   and **no model call at all**. That last part is not an optimisation: a model
   asked to find improvements in a system with no measured problems will find
   some, and they will be invented.
2. **Anything that does not map back to a finding is dropped**, not repaired.
   The same trade `memory._parse_memories` makes, for the same reason: a
   dropped line costs less than an invented one. The model can write any
   sentence it likes; it cannot attach one to a finding that does not exist.
3. **The inventory is rendered by code** from what the system reports. The
   model is given facts and asked for a judgement. It is never asked what the
   facts are.

## §15's own example cannot be produced, and is not faked

The section's flagship line is:

> *"The current model is using most of the available VRAM, but your gaming PC
> has significantly more capacity. I recommend benchmarking a larger model
> there."*

**Nothing records VRAM capacity.** `Node` carries a name, a base URL, a
runtime, a status, latency, and the models it reported. A `Model` carries
`size_bytes` — how big it is, not how much room there is.

So the briefing tells the model what it does *not* know, in the imperative:

```
You do NOT know how much memory any machine has, or what hardware exists
beyond what is listed. Never state a capacity, a speed or a price.
```

Producing that example sentence would mean inventing a number about hardware.
That is the failure this is most likely to have and the one that would
discredit everything else it says.

Making it producible means recording capacity per node — a change to what is
*collected*, not to what is read, and the same shape as the call-kind gap that
kept latency drift out of Module 36.

## Routed, not `brain.ask`

The first version of the route called `brain.ask` and
`test_no_new_unrouted_caller_appears` caught it. It was right to: an unrouted
call is **not recorded as a generation**, which would have made the advisor's
own model calls invisible to the critique that reads generations.

It goes through `interface.text` at `TaskKind.REASONING` and
`Priority.QUALITY`, which is the nightly pass's situation — nobody is watching
a cursor, and reasoning about your own machine is what the slower, stronger
model is for.

## Reaching a person

`POST /observability/advice`. A `POST` because it costs a generation, like
`/checks/run` — **not** because it changes anything.

The console's findings section gains one control, and it asks a question rather
than taking an action. `test_the_console_offers_no_button` asserted *no button
at all* until this module and was right for as long as nothing else could be
offered; it now asserts what it always meant — exactly one control, it asks,
and none of the words `approve`, `apply`, `dismiss`, `accept` or `ignore`
appear anywhere in the section.

The measurement travels with the advice, on the page and in the response. A
recommendation on its own is an opinion; this one is meant to be arguable.

## What this does not do

- **It approves nothing and applies nothing.** §16's second half — backup,
  sandbox, test, deploy, monitor, roll back — is priority 13 and a separate
  thing entirely.
- **It does not run on a schedule.** Advice nobody asked for, generated
  nightly, is a queue that fills. It is asked for.
- **It is not stored.** Like the findings it comments on: a recommendation
  describes a window that has since moved.
