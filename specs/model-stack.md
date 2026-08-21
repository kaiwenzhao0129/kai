# Local model stack

The model that runs *inside* Kai — not the coding assistant used to build it.

## Principle

Do not run multiple models at the start. Build Kai with a single main brain,
but design the architecture so models can be swapped or added later.

The goal is not the smartest model. The goal is: good conversation, consistent
personality, long-term memory, tool calling, low latency, runs locally for years,
and does not require constant maintenance.

## Status: running

As of 2026-08-21 this is no longer a plan. Ollama runs on the host in Docker on
the RTX 3080, with `qwen3:14b` pulled and serving at `127.0.0.1:11434` at
**75.6 tok/s** warm. See the "Runtime environment" section of `CLAUDE.md` for the
deployment details.

The one number that shapes design: the eGPU is on **PCIe 4.0 x2**, so loading a
9.5 GB model takes ~50 s. Keep the model resident; do not design anything that
loads models on demand.

## Where Kai actually runs — historical note

Resolved: the main desktop is the runtime, and per the owner it *is* the MS-01
with all resources allocated to it. The `ms-01-proxmox` tailnet node is a
separate, long-offline identity and is not involved.

Everything in the table below was measured on the **Minisforum "Venus Series"**
box (`kaiwen-venus-series`, 100.68.170.10), which is *not* where Kai will run.
Treat it as a lower bound and a reference point, not as the target spec. Whether
the RTX 3080 eGPU follows Kai to the MS-01 is also undecided — and that single
question determines whether any of the model sizing below applies at all.

**Do not commit to a model or a runtime until the MS-01 has been surveyed.**

## Reference hardware (the Venus box, not the target)

The brainstorm assumed *"RTX 3080 10GB / possibly 3080 Ti 12GB, 64GB RAM,
MS-01 workstation"*. Measured on the Venus box, 2026-08-21:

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

**The MS-01 is a different machine — and it is the real target.** Confirmed by
the owner. So the RAM and GPU figures above describe the wrong computer. They are
kept here only because they are the only measured numbers that exist; replace
this entire section once the MS-01 is online and surveyed.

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

Storage planning is deferred until the MS-01 is surveyed — its disks are unknown.

On the Venus box, `/srv/ai/models` exists and is empty on the 1.8 TB disk, while
Docker's root and Ollama's default (`~/.ollama/models`) both live on the 930 GB
NVMe. Whatever machine Kai lands on, point model storage somewhere deliberate or
the system disk fills with weights.

The 2.7 TB disk on the Venus box belongs to **Jellyfin**. It is out of scope for
Kai — do not plan storage around it.
