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

Re-verified 2026-08-25: container `ollama` (image `ollama/ollama`) up, listening
on `127.0.0.1:11434`, serving `qwen3:14b` and `embeddinggemma:latest`, with
`llama-server` holding **10210 MiB** of VRAM — the model is resident, as intended.

The one number that shapes design: the eGPU is on **PCIe 4.0 x2**, so loading a
9.5 GB model takes ~50 s. Keep the model resident; do not design anything that
loads models on demand.

## Where Kai runs

**One machine, two names.** The always-on runtime is `kaiwen-venus-series`
(100.68.170.10). Its DMI strings report Minisforum "Venus Series" / board AHWSA
/ vendor "Micro Computer (HK) Tech Limited"; the owner calls the same box the
MS-01. These are not two computers and there is no second machine to survey. The
RTX 3080 is in an eGPU enclosure attached to it and is not going anywhere.

The `ms-01-proxmox` tailnet node (100.111.209.52) is a separate, long-offline
identity and is not involved in Kai.

The numbers below are therefore **the target spec**, not a reference point.

## Runtime hardware

The original brainstorm assumed *"RTX 3080 10GB / possibly 3080 Ti 12GB, 64GB
RAM, MS-01 workstation"*. Measured on the box, 2026-08-21 and re-verified
2026-08-25:

| | Assumed | **Actual** |
|---|---|---|
| GPU | 3080 10 GB, maybe 12 | **RTX 3080 12 GB** (driver 595.84, eGPU, PCIe 4.0 x2) |
| RAM | 64 GB | **32 GB** (30 GiB usable) |
| CPU | — | **i5-12600H**, 16 threads |
| Disks | — | 931.5 GB NVMe + 1.8 TB `sda` + 2.7 TB `sdb` |

One thing follows.

**VRAM is fine; RAM is half what was assumed.** 12 GB VRAM comfortably fits a
14B model at 4-bit (~9 GB), so the 7B-14B target holds. But 32 GB of system RAM
means far less headroom for CPU offload, for a second model held in memory, or
for running the desktop, Docker and a model simultaneously. Treat "one model
resident at a time" as a constraint, not a preference.

## Recommended first stack

| Layer | Choice | Note |
|---|---|---|
| LLM | Qwen, 14B class, quantized | Strong reasoning, good tool calling, strong English + Chinese |
| Runtime | Ollama | Later llama.cpp or vLLM if needed |
| Speech-to-text | faster-whisper | |
| Text-to-speech | Piper | |
| Vision | *later* | Competes for the same 12 GB |
| Memory | SQLite + embeddings | |

All of this is in place except vision. Ollama runs containerised on the `nvidia`
runtime via `nvidia-container-toolkit`; see `deploy/ollama.yml`.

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
> down. It has not been. This is now the *only* open hardware question — the
> runtime host itself is settled.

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

`/srv/ai/models` exists and is empty on the 1.8 TB `sda`, while Docker's root and
Ollama's default (`~/.ollama/models`) both live on the 931.5 GB NVMe. Point model
storage somewhere deliberate or the system disk fills with weights.

The 2.7 TB `sdb` belongs to **Jellyfin**. It is out of scope for Kai — do not
plan storage around it.
