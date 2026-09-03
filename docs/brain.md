# Brain

The only module that talks to language models. Callers do this:

```python
from kai.brain import Brain
from kai.config import load_config

brain = Brain.from_config(load_config())
print(brain.ask("what is a mini PC?"))
```

They never learn which model answered. That is the whole point of the module.

## How to switch models

Everything is configuration. Nothing in Kai imports a model name.

**A different model on the same backend** — change one variable:

```bash
KAI_BRAIN_MODEL=qwen3:8b
```

**A different backend entirely** — change the provider:

```bash
KAI_BRAIN_PROVIDER=echo      # no network, no GPU, deterministic
```

**Full set of variables** (all optional, defaults in `src/kai/config.py`):

| Variable | Default | Meaning |
|---|---|---|
| `KAI_BRAIN_PROVIDER` | `ollama` | which adapter |
| `KAI_BRAIN_MODEL` | `qwen3:14b` | model name the backend knows |
| `KAI_BRAIN_BASE_URL` | `http://127.0.0.1:11434` | where the backend listens |
| `KAI_BRAIN_TIMEOUT` | `120` | seconds before giving up |
| `KAI_BRAIN_THINK` | `false` | `true`, `false`, or `unset` — see below |
| `KAI_BRAIN_CONTEXT` | `16384` | context window in tokens — see below |
| `KAI_BRAIN_RESERVE` | `1024` | of that window, held back for the answer |
| `KAI_BRAIN_KEEP_ALIVE` | `-1` | how long the model stays in VRAM; `-1` never unloads, `unset` defers to the server |
| `KAI_BRAIN_PRELOAD` | `true` | load the model at startup rather than on the first question |
| `KAI_BRAIN_MAX_TOKENS` | unset | cap on answer length |
| `KAI_BRAIN_TEMPERATURE` | unset | 0–2 |
| `KAI_BRAIN_TOP_P` | unset | 0–1 |
| `KAI_BRAIN_REPEAT_PENALTY` | unset | 0–2 |
| `KAI_BRAIN_SEED` | unset | fixes output, for benchmarking |
| `KAI_BRAIN_EMBED_MODEL` | `embeddinggemma` | model for semantic memory recall; `unset` disables — see below |

The sampling four are unset on purpose. Qwen ships tuned values in its
Modelfile, and a default here would silently override them — so `None` means
"send no field", exactly as with `KAI_BRAIN_THINK`. The two settings that *do*
have defaults are the two where the backend's own default is wrong for Kai: the
context window and residency.

## The context window

Ollama's default window is small — 4096 tokens in current versions, 2048 in
older ones — and an over-long prompt is not rejected. It is **truncated from the
front**, and the front is where the system prompt lives. So the failure mode is
not an error: it is Kai quietly losing its personality and every recalled memory
partway through a long conversation, in exactly the conversations where they
matter most.

A personality prompt, five recalled memories, twenty turns of history and a
couple of tool results pass 4096 easily. `KAI_BRAIN_CONTEXT` is therefore always
sent, and Kai measures its own prompt against it before sending.

**The window is not free, and what it costs depends on the server.** Measured
on the host (RTX 3080 12 GB, `qwen3:14b` Q4_K_M, generating 230 tokens):

| Window | fp16 KV cache | q8_0 + flash attention |
|---|---|---|
| 4096 | 69.0 tok/s · 9498 MiB | — |
| 8192 | 68.5 tok/s · 10142 MiB | 65.3 tok/s · 9544 MiB |
| **16384** | 15.1 tok/s · 10918 MiB | **65.7 tok/s · 10232 MiB** — default |
| 32768 | — | 10.2 tok/s · 10898 MiB |

The collapse to 15 tok/s is not gradual degradation. It is the card running out
of room and spilling to the host, and across an external link that is ruinous.
The link loads a model at 2.4 GB/s; that does not help, because bulk transfer
and per-token random access are different problems.
So the window is bounded by VRAM rather than by the model, which handles 40960.

Quantizing the cache roughly halves what a token costs to hold — 157 KB
measured at fp16, 86 KB at q8_0 — and that is what moves 16384 from unusable to
free, for about 4% of throughput. 32768 does not fit either way.

The default therefore assumes the server runs with `OLLAMA_FLASH_ATTENTION=1`
and `OLLAMA_KV_CACHE_TYPE=q8_0`. Both are set in `deploy/ollama.yml`, which is
in this repository for exactly that reason: without them 16384 is a fourfold
slowdown rather than a larger window, and nothing logs the difference.

### What 16384 actually costs: the embedder, not the chat

The table above measures `qwen3:14b` alone. In practice `embeddinggemma` shares
the card, and it is the one that pays. Measured 2026-09-03 with both resident:

| Window | chat | `qwen3:14b` | `embeddinggemma` | one embedding |
|---|---|---|---|---|
| 4096 | 66.2 tok/s | 9.3 GB | 100% GPU | 57 ms |
| 8192 | 66.5 tok/s | 9.7 GB | 100% GPU | — |
| **16384** | 64.6–66.9 tok/s | 10 GB | **91%/9% CPU/GPU** | **109 ms** |

Chat throughput is flat across a fourfold range of window — 64.6 to 66.9 is
noise. The window does not cost generation speed at all, once the cache is
quantized.

What it costs is 700 MB of headroom. At 16384 the embedder no longer fits
beside the model and spills, and embedding takes about twice as long. That is
the whole trade: **16384 tokens of context against roughly 52 ms per embedding
call**, a handful of which happen per turn, against a reply measured in seconds.

Keep 16384. This is recorded because the opposite was proposed on the strength
of a number that turned out to be an artifact - self-check probes generate two
tokens, where fixed per-call overhead dominates and the GPU reads as 21-28
tok/s. Over a real 200-token generation it is 66.9, which agrees with the table
above. See `docs/observability.md`; the short version is that a two-token
throughput figure is not a throughput figure.

## Trimming, and why it is estimated

`kai.brain.budget` measures a conversation before it is sent and, if it does not
fit, drops the **oldest** turns. The system prompt and the question being asked
are pinned; what survives between them is contiguous, because a conversation
with holes in it reads to the model as a run of non-sequiturs.

It runs on an *estimate*, not a count. Counting exactly means shipping the
model's tokenizer, and the brain is standard-library only by design. So the
estimate is tuned to err high — under-estimating costs the system prompt,
over-estimating costs a turn that would have fitted, and those are not
symmetric. CJK characters are counted at roughly one token each rather than the
alphabetic ~3.5 characters per token, since a Chinese conversation measured the
English way comes out about four times too small.

**Tool schemas are part of the prompt and are charged for.** They arrive beside
the messages rather than inside one, so anything counting message content misses
them entirely — and the five built-in tools are about 415 tokens, sent on every
tool-enabled call.

The estimate is checked rather than trusted: Ollama returns `prompt_eval_count`,
the real number, and the brain warns on **any** under-estimate. Not a tolerance
around one — the contract is that the number errs high, so a request that came
in over it has broken that contract however narrowly, and the failure it guards
against gives no other warning.

### What that check caught

It worked, and the answer was that the estimate erred *low* — the one direction
the design exists to prevent. Sixteen measurements against `qwen3:14b`:

```
guessed ~249 tokens, backend counted 659
guessed ~405 tokens, backend counted 866
guessed ~787 tokens, backend counted 1195
```

The gap was near-constant at 380–460 tokens whatever the prompt size, which is
the signature of a fixed block nobody was counting rather than a wrong rate. It
was the tool schemas. An earlier 25% tolerance meant the warning fired on every
call and was read as noise rather than as the bug it was.

Counting them removed that bias. Running it live afterwards found a second one.

### Characters were the wrong unit

With the schemas counted, one short call still came in over. Measuring content
types against `qwen3:14b` showed why:

| content | chars/token |
|---|---|
| prose | 5.00 |
| python source | 4.33 |
| indented JSON | 3.12 |
| **file listing** | **1.91** |

`CHARS_PER_TOKEN` was 3.5, so a directory listing under-counted by nearly half —
and that content is not exotic. It is what `list_directory` returns and what the
agent loop feeds straight back into the conversation.

A tokenizer splits on *boundaries*, not characters: `the` and `assistant` cost
one token each. So the estimate now counts word runs, long-word continuations,
digits, symbols, newlines (a line break is its own token, unlike a space), CJK,
and the whitespace that is not absorbed. `REQUEST_OVERHEAD_TOKENS` covers the 17
tokens of template scaffolding every request carries whatever is in it — a
proportional margin cannot cover a fixed cost.

Measured against the live model across prose, a file listing, indented JSON,
Python source, log lines, Chinese and a mixture: **no under-estimates, and the
tightest margin is 1.15x.** A fourteen-call orchestrator run produced no
under-estimates either.

### What it costs

Erring high is not free. Tool-bearing agent turns estimate at roughly **1.5x**
their real size, mostly because tool schemas are JSON and JSON is where symbols
over-price worst. On a 16k window that leaves perhaps a third of the context
unused before trimming starts.

That is accepted rather than tuned away. Symbols genuinely cost about a token
each in path-like text and about 0.6 in JSON, and no cheap feature separates the
two — so the choice is over-pricing JSON or under-pricing directory listings.
The first drops a turn; the second silently drops the system prompt.

Trimming happens in `complete()` and `complete_stream()` rather than in
`build_messages()`, because those are the only places every request passes
through. The agent loop assembles its own conversation and appends up to 4000
characters of tool output per iteration — the largest single source of overflow
in the codebase, and one that message assembly never sees.

## Embeddings

`brain.embed(texts)` turns text into vectors, using a **separate, small model**
from the one that answers questions — embedding and answering are different
jobs, and the model good at one is not the model good at the other. It is off
until `KAI_BRAIN_EMBED_MODEL` names a model that has been pulled on the host.

It lives here for the same reason everything else does: the brain is the only
module allowed to talk to a model. Memory is the consumer, and receives this as
a plain callable — the same arrangement as the summariser — so memory never
learns that a model exists. What memory does with the vectors is
`docs/memory.md`.

Requests are batched (Ollama takes a list and returns a vector per input), which
is what makes backfilling a database of memories one round trip rather than
hundreds. The embedding model gets the same `keep_alive` as the chat model,
since a model evicted between questions would pay a load cost on a path the user
is waiting on.

## Preloading

Ollama loads a model on demand. Here that is about 7 seconds (see below), and
somebody pays it: either the backend at startup, or the person who asks the
first question.

`Brain.warm()` loads the model without generating anything, and the backend
calls it on a daemon thread at startup. A background thread rather than the
lifespan itself, because a 50-second lifespan would hold `/health` down long
enough for a supervisor to conclude the service had failed to boot.

`warm()` never raises. A failed preload is a slow first answer, not a backend
that refuses to start — which also means an Ollama version that declines the
empty-messages preload form degrades to the old behaviour instead of crashing.
Set `KAI_BRAIN_PRELOAD=false` to leave the GPU alone until Kai is actually used.

## Thinking mode is off by default

Reasoning models emit a long internal monologue before answering. Measured on
this host with `qwen3:14b`, same question both ways:

| | tokens | eval time | answer |
|---|---|---|---|
| `think=true` | 398 | 5.93 s | one sentence |
| `think=false` | 22 | 0.31 s | one sentence |

**Nineteen times faster for the same answer.** For a conversational assistant
that is not a close call, so `KAI_BRAIN_THINK` defaults to `false`. Set it to
`true` for reasoning-heavy work where the monologue earns its latency, or to
`unset` to send no field at all and leave the model's own default alone.

Not every model has a thinking toggle. If the backend rejects the field, the
adapter logs a warning, drops it, and retries once — then remembers, so the cost
is paid once per process rather than per call. A model without the feature is
not an error.

## How to add a backend

Adding llama.cpp or vLLM later means writing one file and registering it. No
other part of Kai changes.

1. Write a class satisfying `kai.brain.adapters.base.Adapter`: `complete()`,
   `available()`, `list_models()`, plus `name` and `model` attributes.
2. Raise the shared errors — `AdapterUnavailableError` when unreachable,
   `ModelNotFoundError` when the model is missing, `BrainTimeoutError` on
   timeout. Callers handle those without knowing the backend.
3. Register it in `build_adapter()` in `kai/brain/adapters/__init__.py`.
4. Take an injectable transport, as `OllamaAdapter` does, so it is testable
   without a running server.

## Prompts are not code

They live in `src/kai/brain/prompts/*.md` and are read via
`importlib.resources`, so editing Kai's persona is a text edit and shows up as
a readable diff. `prompts.load()` reads one; `prompts.available()` lists them.

## Recommended models for this hardware

The runtime host has an RTX 3080 with **11.6 GiB** usable VRAM, and the machine
has 32 GB of system RAM shared with a dev VM.

| Model | VRAM (Q4) | Verdict |
|---|---|---|
| `qwen3:14b` | ~9.5 GB | **current default.** 65.7 tok/s warm at 16384 context. Fits with room to spare |
| `qwen3:8b` | ~5.5 GB | faster, leaves VRAM free for a second model or games |
| `qwen3:4b` | ~3 GB | for latency-sensitive paths like wake-word or routing |
| 30B+ | exceeds VRAM | would spill to system RAM and crawl. Do not |

## The constraint that shapes this module

The RTX 3080 is an **eGPU on a PCIe 4.0 x2 link**. Inference happens on-GPU and
is unaffected — 65.7 tok/s. But *loading* 9.5 GB across two lanes takes about
**7 seconds**, and that is a floor rather than a tuning target: 8.7 GiB at
roughly 1.3 GB/s effective.

Earlier revisions of this document put that figure at 50 seconds and blamed the
link. The 50 seconds was real but it was the *disk* — the model store sat on
the 1.8 TB platter, where a cold read runs at about 160 MB/s, so load time
swung between 7 s and 50 s depending on what the page cache happened to hold.
The store now lives on the NVMe (`deploy/ollama.yml`) and a load is 7.0 s
consistently.

Consequences, which are design constraints rather than tuning notes:

- **Keep models resident.** Every request sends `keep_alive` itself, so the
  guarantee survives someone restarting the container without the environment
  variable. Note the direction of that override: a per-request value *wins*
  over the server's, so the two have to agree — both are now `-1`. A duration
  was wrong for something ambient: an hour's lease expires overnight, which
  makes the first question of the morning the one that waits.
- **Pay the load cost at startup**, not in the user's first question. See
  Preloading above.
- **Do not build a router that swaps models per request.** The `model-stack.md`
  Version 2 design would pay ~7 s per switch on this link, every switch,
  forever.
- **`KAI_BRAIN_TIMEOUT` defaults to 120 s** so a cold first request succeeds
  rather than timing out at some tidier-looking value like 30.

`Completion.duration_s` is taken from Ollama's `eval_duration`, not wall clock,
so reported tok/s measures generation and is not polluted by load time. A cold
request measured end-to-end looks like 2.5 tok/s; the same request warm is 75.

## Streaming

```python
for fragment in brain.stream("explain PCIe lanes"):
    print(fragment, end="", flush=True)
```

`stream()` is **optional** on the adapter protocol. A backend that cannot stream
simply does not define it; `Brain.stream()` then yields the whole answer as one
fragment, so callers need one code path rather than two.
`brain.supports_streaming()` reports which is happening.

Errors translate exactly as in `complete()`, but they can only be raised
*before* the first fragment. Once a caller is consuming, a mid-stream failure
would otherwise look like a short answer — which is why the backend emits an
explicit `error` event rather than truncating silently.

## What this module deliberately does not do

**It is stateless.** `ask()` takes optional `history` from the caller and
remembers nothing between calls. Conversation state belongs to the memory module
(`specs/05-memory.md`). A brain that remembered things would be two modules.

**It does not retry.** A failed call raises. Retry policy depends on the caller.

## Known gaps

- Prompt size is estimated, not counted. The estimate errs high and is checked
  against `prompt_eval_count` on every response, but a conversation in a script
  it was not tuned for could still be measured wrong. The log says when.
- A `Brain` built by hand — `Brain(adapter)` rather than `Brain.from_config()` —
  has no budget and sends whatever it is given. Every caller in `src/` uses
  `from_config`; this is a footgun for future ones.
- The 8192-token window and its VRAM cost are calculated from the model
  architecture, not measured on the host. Nothing here has been run against the
  real GPU yet.
- `raw` on `Completion` leaks provider shape by design, for debugging only —
  do not read it from callers
