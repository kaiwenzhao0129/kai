# Local model stack

The model that runs *inside* Kai — not the coding assistant used to build it.

## Principle

Do not run multiple models at the start. Build Kai with a single main brain,
but design the architecture so models can be swapped or added later.

The goal is not the smartest model. The goal is: good conversation, consistent
personality, long-term memory, tool calling, low latency, runs locally for years,
and does not require constant maintenance.

## Verified hardware — corrects the planning notes

The brainstorm assumed *"RTX 3080 10GB / possibly 3080 Ti 12GB, 64GB RAM,
MS-01 workstation"*. Measured on the host, 2026-08-21:

| | Assumed | **Actual** |
|---|---|---|
| GPU | 3080 10 GB, maybe 12 | **RTX 3080 12 GB** (driver 595.84) |
| RAM | 64 GB | **32 GB** (30 GiB usable) |
| Host | MS-01 workstation | **Minisforum "Venus Series"**, i5-12600H, 16 threads |

Two things follow.

**VRAM is fine; RAM is half what was assumed.** 12 GB VRAM comfortably fits a
14B model at 4-bit (~9 GB), so the 7B-14B target holds. But 32 GB of system RAM
means far less headroom for CPU offload, for a second model held in memory, or
for running the desktop, Docker and a model simultaneously. Treat "one model
resident at a time" as a constraint, not a preference.

**The MS-01 is a different machine.** `ms-01-proxmox` exists on the tailnet but
has been offline for weeks. The machine Kai actually runs on is the Venus-series
mini PC. If the intent was always to host Kai on the MS-01, that is an
undocumented migration, and `CLAUDE.md`'s "Mini PC / home server" row should say
which box it means.

## Recommended first stack

| Layer | Choice | Note |
|---|---|---|
| LLM | Qwen, 14B class, quantized | Strong reasoning, good tool calling, strong English + Chinese |
| Runtime | Ollama | Later llama.cpp or vLLM if needed |
| Speech-to-text | faster-whisper | |
| Text-to-speech | Piper | |
| Vision | *later* | Competes for the same 12 GB |
| Memory | SQLite + embeddings | |

Ollama is **not currently installed** on the host. Docker 29.7.2 and
`nvidia-container-toolkit` 1.20.0 are, with the `nvidia` runtime registered — so
containerised GPU inference is wired but has never been exercised.

### Why not Llama or Mistral first

Llama is a safe choice with a huge ecosystem and plenty of tutorials, but is
sometimes less efficient than newer competitors. Mistral is very fast and cheap
on hardware, but ranks below Qwen for companion-style personality.

### Why not a 70B model

A 70B model needs enormous resources. On this hardware it would run very slowly
or lean hard on CPU and RAM — and with 32 GB, not 64, that is worse than the
brainstorm assumed. **A slow assistant feels worse than a slightly less
intelligent fast one.**

## Evolution

**Version 1** — one model.

```
Kai -> Main Brain -> one local model
```

Qwen 14B + memory + tools. This already feels surprisingly capable.

**Version 2** — add a router.

```
"Explain quantum physics" -> general model
"Fix my Python code"      -> coding model
"What is this object?"    -> vision model
```

**Version 3** — multiple models loaded dynamically (Qwen chat / DeepSeek coder /
vision). On 32 GB RAM and 12 GB VRAM this means *swapping*, not co-residency.

> Per `CLAUDE.md`: do not implement remote model execution until the network/API
> architecture between the host and the gaming PC has been inspected and written
> down. It has not been.

## The model is not the personality

A common misunderstanding is that picking the right model produces a companion.
It does not. Personality comes from the personality prompt, memory, tools,
interaction history, voice and UI. The model is just the brain.

**A weaker model with excellent memory and tools feels more personal than a
stronger model with no memory.**

This is why the first challenge is not intelligence — it is making the pipeline
work end to end:

```
Voice -> Brain -> Memory -> Tool -> Response
```

Once that works, upgrading the model in two years is a weekend project rather
than a rebuild.

## Storage note

`/srv/ai/models` already exists on the 1.8 TB disk and is empty. Docker's data
root is `/var/lib/docker` on the 930 GB NVMe. Ollama defaults to
`~/.ollama/models`, also on the NVMe. Point model storage at `/srv/ai/models`
deliberately, or the NVMe will fill with model weights.
