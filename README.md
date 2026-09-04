# kai

A local-first AI assistant.

Kai runs on hardware you own. Models, data, and runtime state stay on the machine
rather than in someone else's cloud, and the assistant is assembled from small
replaceable parts instead of one monolith.

## Status

All twenty-two specified modules (0-21) are implemented — brain, backend,
desktop frontend, memory, tools, planner, vision, personality, diary, nodes,
router, orchestrator, context, knowledge, skills, tasks, events, governance,
observability, outbound. Runtime infrastructure is in place too; the build order
in [CLAUDE.md](CLAUDE.md) is at its last item.

`python -m kai` still only reports its configuration and exits — wiring modules
together is the backend's job, not the entry point's. The two entry points that
do something are `kai-backend` (the API and the dashboard) and `kai-desktop`.

## Quick start

On a machine that has never built this before, install the venv package first.
Ubuntu splits it out of the Python package, so `python3 -m venv` is present but
cannot bootstrap pip without it:

```bash
sudo apt install python3.14-venv
```

Skipping it fails at the first command with *"ensurepip is not available"* and
leaves a `.venv` that has no `pip` in it — which then fails again, more
confusingly, on the second. The venv in this repository was originally created
with `--without-pip` to work around exactly that, so the prerequisite has cost
somebody an afternoon once already.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m kai
```

Before pushing, run what CI runs — **all three**, because they fail
independently and `ruff check` passing says nothing about formatting:

```bash
.venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/ruff format --check .    # `ruff format .` to fix
.venv/bin/mypy
```

Copy `.env.example` to `.env` to change any setting.

Module specifications live in [`specs/`](specs/); the layout and the rules it
enforces are described in [`docs/architecture.md`](docs/architecture.md).

## How it is put together

Two machines, one bridge:

```
   Dev VM  ──git──▶  GitHub  ──git──▶  Ubuntu Host
  (coding)                            (always-on runtime, RTX 3080)
```

Code is written in an isolated development VM. GitHub is the source of truth. The
Ubuntu host pulls what has been tested and runs it — it owns the GPU, the storage,
and every always-on service.

The intended shape of the assistant itself:

```
                 KAI
                  │
          ┌───────┴───────┐
        CORE            BRAIN
          └───────┬───────┘
          ┌───────┴───────┐
        TOOLS         SERVICES
          │               │
   camera, voice,    local models,
   scheduler         remote models
```

Local models run on the home server's RTX 3080. Routing to a second machine is
implemented (modules 11 and 12) but rarely exercised: the gaming PC is at a
different site and usually off, as measured in [`docs/network.md`](docs/network.md).
Routing rules name capabilities, never machines.

## Repository layout

| Path | Purpose |
|---|---|
| `CLAUDE.md` | Architecture, conventions, and the standing brief for agents |
| `src/kai/` | One package per module; `backend/` wires them together |
| `specs/` | The module specifications, and the order they were built in |
| `docs/` | What each module does, and the measurements behind the decisions |
| `tests/` | One file per module; `pytest` runs the lot in ~35 s |
| `deploy/` | systemd units, the Ollama container, the GPU watchdog |

## Working on this

Read [CLAUDE.md](CLAUDE.md) first. Two rules matter more than the rest:

- **Secrets never enter git.** Real values live in a gitignored `.env`; only
  `.env.example` is committed.
- **Infrastructure is inspected, never assumed.** Check the live system before
  changing disks, GPU, networking, or services — and ask before changing them.

## License

Not yet chosen.
