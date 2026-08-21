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

- **Keep models resident.** The server runs with `OLLAMA_KEEP_ALIVE=1h`.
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

- No token counting before sending, so an over-long history fails at the server
- `raw` on `Completion` leaks provider shape by design, for debugging only —
  do not read it from callers
