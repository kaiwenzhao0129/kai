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

## The backend

`deploy.sh` installs the code and runs its tests. It does not *run* Kai, and
nothing else did either — the host sat with every module deployed and no process
serving any of them.

```bash
cp deploy/kai-backend.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now kai-backend
```

```bash
systemctl --user is-active kai-backend
curl -s http://127.0.0.1:8765/health
```

A **user** unit, not a system one: it matches the host's other always-on
services, and there is no passwordless sudo there anyway. That only works
because lingering is enabled — check it, because without it a user unit dies
with the session and an "always-on" runtime quietly stops being one:

```bash
loginctl show-user "$USER" -p Linger      # want: Linger=yes
```

The bind stays on loopback. `load_config()` refuses to start on a routable
address without `KAI_AUTH_TOKEN`, so opening it to the tailnet for the Pi or
another machine is a deliberate two-part change, not a single edit that silently
exposes an unauthenticated model endpoint.

### The hardening, and the three options that will break it

`ProtectSystem=strict` mounts the filesystem read-only and `ReadWritePaths`
opens exactly one directory: Kai's data. That is worth more than it looks after
Module 6. `KAI_TOOLS_ALLOWED_PATHS` is honoured by the built-in file tools
*because they choose to be*, and `docs/skills.md` states plainly that a loaded
skill is under no such obligation. This unit makes the kernel refuse what the
application merely declines to do.

`ProtectKernelTunables`, `ProtectKernelModules` and `ProtectControlGroups` are
deliberately absent. Adding them does not harden the service, it stops it:

```
Main PID: 595643 (code=exited, status=218/CAPABILITIES)
```

They need capabilities the per-user systemd manager does not have. They are
system-unit options, and in a user unit they are a startup failure wearing the
costume of a stricter sandbox.

### No `Environment=` lines, on purpose

Configuration comes from `~/kai/app/.env`, which `config.py` locates from its
own path rather than the working directory. A setting duplicated into the unit
would be a second place to change it and a first place to forget.

## What is deliberately not here

`deploy.sh` still lives only on the host. It refuses to run against a dirty
checkout, which is the rule that keeps the host running pushed code rather than
someone's working tree — worth bringing into the repository, but it is a
separate change from this one.
