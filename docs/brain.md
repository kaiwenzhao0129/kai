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
| `KAI_BRAIN_CONTEXT` | `8192` | context window in tokens — see below |
| `KAI_BRAIN_RESERVE` | `1024` | of that window, held back for the answer |
| `KAI_BRAIN_KEEP_ALIVE` | `1h` | how long the model stays in VRAM; `unset` to defer to the server |
| `KAI_BRAIN_PRELOAD` | `true` | load the model at startup rather than on the first question |
| `KAI_BRAIN_MAX_TOKENS` | unset | cap on answer length |
| `KAI_BRAIN_TEMPERATURE` | unset | 0–2 |
| `KAI_BRAIN_TOP_P` | unset | 0–1 |
| `KAI_BRAIN_REPEAT_PENALTY` | unset | 0–2 |
| `KAI_BRAIN_SEED` | unset | fixes output, for benchmarking |
| `KAI_BRAIN_EMBED_MODEL` | unset | model for semantic memory recall — see below |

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

**The window is not free.** The KV cache for `qwen3:14b` — 40 layers, 8 KV
heads, head dimension 128, fp16 — costs roughly 160 KB per token:

| Window | KV cache | With the 9.5 GB model | Verdict |
|---|---|---|---|
| 4096 | ~0.7 GB | 10.2 GB | fits, but truncates real conversations |
| **8192** | **~1.3 GB** | **10.8 GB** | **default.** Fits 11.6 GB with headroom |
| 16384 | ~2.6 GB | 12.1 GB | exceeds VRAM; spills and crawls |

That is calculated from the architecture, not measured — check `nvidia-smi` on
the host before raising it. To buy a larger window without the VRAM, run the
server with `OLLAMA_KV_CACHE_TYPE=q8_0`, which quantizes the cache and roughly
halves these numbers.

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

The estimate is checked rather than trusted: Ollama returns `prompt_eval_count`,
the real number, and the brain logs a warning when the guess was more than 25%
low.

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

Ollama loads a model on demand. Here that is about 50 seconds (see below), and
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
| `qwen3:14b` | ~9.5 GB | **current default.** 75.6 tok/s warm. Fits with room for context |
| `qwen3:8b` | ~5.5 GB | faster, leaves VRAM free for a second model or games |
| `qwen3:4b` | ~3 GB | for latency-sensitive paths like wake-word or routing |
| 30B+ | exceeds VRAM | would spill to system RAM and crawl. Do not |

## The constraint that shapes this module

The RTX 3080 is an **eGPU on a PCIe 4.0 x2 link**. Inference happens on-GPU and
is unaffected — 75.6 tok/s. But *loading* a 9.5 GB model across two lanes takes
about 50 seconds.

Consequences, which are design constraints rather than tuning notes:

- **Keep models resident.** The server runs with `OLLAMA_KEEP_ALIVE=1h`, *and*
  every request sends `keep_alive` itself — so the guarantee survives someone
  restarting the container without that environment variable.
- **Pay the load cost at startup**, not in the user's first question. See
  Preloading above.
- **Do not build a router that swaps models per request.** The `model-stack.md`
  Version 2 design would pay ~50 s per switch on this link.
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
