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

The one number that shapes design: loading `qwen3:14b` takes **~7 s**, sustaining
about 2.4 GB/s over the eGPU link. Keep the model resident anyway — seven
seconds of silence before the first word of an answer is still the difference
between a conversation and a form submission — but the link is not the reason.

A previous version of this file said ~50 s and blamed PCIe 4.0 x2. Both halves
were wrong. Measured 2026-08-28: 6.6 s, confirmed independently at 6.5 s. The
old figure works out to ~190 MB/s, which is spinning-disk speed and consistent
with the models having lived on the HDD when it was taken; they are on the NVMe
now. And x2 is not a downgrade here: USB4 can only tunnel ~3.4-4 GB/s to PCIe,
so a x4 link would carry no more (`CLAUDE.md`).

**What that changes.** "Do not design anything that loads models on demand" was
this file's rule and it no longer follows. A 7 s swap is a real cost and not a
prohibitive one, which is what makes Module 12 routing between two models on one
node worth considering rather than dismissing.

## Where Kai runs

**One machine, two names.** The always-on runtime is `kaiwen-venus-series`
(100.68.170.10). Its DMI strings report Minisforum "Venus Series" / board AHWSA
/ vendor "Micro Computer (HK) Tech Limited"; the owner calls the same box the
MS-01. These are not two computers, and there was no second machine to survey
when this was written — the gaming PC joined the LAN and the node registry on
2026-09-14, so there is one now, and it is a different box rather than a third
name for this one. The RTX 3080 is in an eGPU enclosure attached to this
machine; on 2026-09-14 that enclosure spent an afternoon unplugged after a house
move, which is worth knowing before writing "is not going anywhere" about it
again.

The `ms-01-proxmox` tailnet node (100.111.209.52) is a separate, long-offline
identity and is not involved in Kai.

The numbers below are therefore **the target spec**, not a reference point.

## Runtime hardware

The original brainstorm assumed *"RTX 3080 10GB / possibly 3080 Ti 12GB, 64GB
RAM, MS-01 workstation"*. Measured on the box, 2026-08-21 and re-verified
2026-08-25:

| | Assumed | **Actual** |
|---|---|---|
| GPU | 3080 10 GB, maybe 12 | **RTX 3080 12 GB** (driver 595.84, eGPU over USB4, gen 4 x2 = 3.94 GB/s) |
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

> ~~Per `CLAUDE.md`: do not implement remote model execution until the
> network/API architecture between the host and the gaming PC has been inspected
> and written down. It has not been.~~
>
> **Closed 2026-09-14.** The inspection happened on 2026-08-25 and was
> re-measured after the mini PC moved into the same house as the gaming PC
> (`docs/network.md`). Remote execution is no longer gated, and no longer
> theoretical: the gaming PC runs Ollama on an RX 9070 XT, is registered as a
> node, and reports online at 4 ms. What is still true is that swapping on 12 GB
> is the local constraint — and that a second card with 16 GB is now the obvious
> place to put what does not fit.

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
