# deploy

Host infrastructure that Kai depends on but does not contain.

Everything here runs on the **Ubuntu host**, never in the dev VM — the VM has no
GPU by design (see `CLAUDE.md`).

## Why this directory exists

Kai's Python configuration and the servers it talks to are coupled, and until
now that coupling lived only in one machine's shell history. The sharpest case:
`DEFAULT_BRAIN_CONTEXT` is 16384, which is fast *only* if Ollama runs with a
quantized KV cache. Start the container without it and nothing breaks — Kai
just becomes four times slower, silently, with the cause invisible from inside
the application.

A constant in `config.py` that depends on an environment variable on another
machine is a constant that will eventually be wrong. Putting the container
definition in the repository, next to the code that assumes it, is the cheapest
fix: the assumption is now reviewable in the same diff as the thing assuming it.

## Ollama

```bash
docker compose -f deploy/ollama.yml up -d
```

The model store defaults to `/var/lib/ollama-models` and must be on solid-state
storage. Override for a machine laid out differently:

```bash
KAI_OLLAMA_MODELS=/path/to/models docker compose -f deploy/ollama.yml up -d
```

Verify it came up with the settings that matter:

```bash
curl -s http://127.0.0.1:11434/api/tags | python3 -m json.tool
nvidia-smi --query-gpu=memory.used,memory.total --format=csv
```

With `qwen3:14b` resident at 16384 context, expect roughly **10.2 GB** of the
12 GB card in use. Around 10.9 GB means the KV cache is not quantized — the
container is running without `OLLAMA_KV_CACHE_TYPE=q8_0`, and throughput will
be about a quarter of what it should be.

## What is deliberately not here

`deploy.sh` still lives only on the host. It refuses to run against a dirty
checkout, which is the rule that keeps the host running pushed code rather than
someone's working tree — worth bringing into the repository, but it is a
separate change from this one.
