# kai

A local-first AI assistant.

Kai runs on hardware you own. Models, data, and runtime state stay on the machine
rather than in someone else's cloud, and the assistant is assembled from small
replaceable parts instead of one monolith.

## Status

Early. Infrastructure is being established before any assistant functionality is
built — see the build order in [CLAUDE.md](CLAUDE.md).

Module 0 (foundation) is in place: configuration, logging, an error hierarchy,
packaging, tests, and a stub package per module. There is no assistant
functionality yet — `python -m kai` reports its configuration and exits.

## Quick start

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

Local models run on the home server's RTX 3080; heavier work is intended to route
to a second machine. That routing is not implemented, and will not be until the
network architecture between the two is documented.

## Repository layout

Nothing but scaffolding so far:

| Path | Purpose |
|---|---|
| `CLAUDE.md` | Architecture, conventions, and the standing brief for agents |
| `.gitignore` | Secret, model, and runtime-state exclusions |

## Working on this

Read [CLAUDE.md](CLAUDE.md) first. Two rules matter more than the rest:

- **Secrets never enter git.** Real values live in a gitignored `.env`; only
  `.env.example` is committed.
- **Infrastructure is inspected, never assumed.** Check the live system before
  changing disks, GPU, networking, or services — and ask before changing them.

## License

Not yet chosen.
