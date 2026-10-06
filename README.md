# kai

A local-first AI assistant.

Kai runs on hardware you own. Models, data, and runtime state stay on the machine
rather than in someone else's cloud, and the assistant is assembled from small
replaceable parts instead of one monolith.

## Status: v1, plus six modules since

All thirty-two specified modules (0-31) are implemented, and the build order in
[CLAUDE.md](CLAUDE.md) is at its last item. Six more have been built on top of
it under [`specs/phase-4.md`](specs/phase-4.md) — console (32), structured
personality (33), personality growth (34), companion controller (35),
self-critique (36) and upgrade advisor (37) — so the specification set is 0-37.
The v1 claims below are unchanged by them and are still the honest summary.

**What v1 does.** Kai holds a conversation by text, speech or with an image, and
remembers it. It recalls what it knows when the question is relevant. It turns a
goal into a plan and works the plan, stopping for approval before it changes
anything. It uses read-only tools on its own and asks before anything else. It
runs scheduled work unattended. It chooses which model answers based on what the
work needs. And it keeps answering when its memory, its knowledge or its network
is unavailable, saying which.

**What v1 does not do**, stated because a release that only lists its strengths
is a brochure:

- **It does not keep a video archive.** Since 2026-10-05, Kai can capture one
  frame on an explicit `/vision/camera` request. An optional live mode is being
  added behind a runtime flag: one frame per minute, only while the Gaming PC
  is idle, with frames dropped and only the latest text held in memory. It is
  disabled by default and requires the Windows workload monitor. See
  [`docs/vision.md`](docs/vision.md).

  **It can now be shown one, and it answers.** Since 2026-09-14 `qwen2.5vl:7b`
  runs on the second machine's RX 9070 XT, so `/chat/image` describes a picture
  in 0.51 s on a repeat call while the 3080 keeps `qwen3:14b` resident the
  whole time. That was the deferral this release was written around — a vision
  model did not fit in 12 GB beside the chat model — and it was answered by
  putting it on a different card rather than by choosing between them.
  Measured in [`docs/vision.md`](docs/vision.md).

- **It never acts without approval.** The agent loop runs read-only tools and
  every change waits for a person. That is a deliberate trade, not a gap - tools
  run as the backend's user with no operating-system sandboxing.
- **It uses one machine, with a second one now registered.** Since the evening
  of 2026-09-14 the gaming PC is on this LAN serving `qwen3:14b` from an RX 9070
  XT, and `/status` reports two online nodes. Work still lands locally every
  time: both machines serve the same model and the router prefers the nearer.
  The second node will start mattering when it holds something the 3080 cannot
  ([`docs/network.md`](docs/network.md)).

**Where to look.** `GET /console` is the page a person opens: what Kai is
waiting for you to approve, what it is working on, and whether anything is
failing. Reading it accepts the diary cookie; approving a write needs the token
itself, which the page asks for and keeps only for the browser session.

Each of those claims has a test in
[`tests/test_v1_release.py`](tests/test_v1_release.py), including the ones about
the camera path being explicit and vision-gated. Venus's physical camera path
was smoke-tested in memory with the local `moondream` model.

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

One machine does both jobs, and since 2026-09-14 a second one serves models:

```
  ~/kai/repos/kai ──git──▶ GitHub ──deploy.sh──▶ ~/kai/app
     (edit here)      (source of truth)      (always-on runtime)
  └────────────────── Venus, RTX 3080 12 GB ──────────────────┘
                              │
                     LAN, 1.9 ms │
                              ▼
                     gaming PC — Ollama, RX 9070 XT 16 GB
```

Development and production are two directories on the same Ubuntu host, with
GitHub as the gate between them: `deploy.sh` pulls only what has been pushed and
refuses to run while the runtime checkout is dirty. That host owns the GPU, the
storage, and every always-on service.

An isolated development VM used to do the editing. It was retired on 2026-09-05
and the host took over both jobs; anything describing a VM is history, not
current state.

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
implemented (modules 11 and 12) and, since 2026-09-14, has somewhere to route
to: the gaming PC is on the same LAN running Ollama on an RX 9070 XT, measured
in [`docs/network.md`](docs/network.md). It wins nothing yet — it serves the
same model as the local node, and the nearer node takes every tie. Routing rules
name capabilities, never machines.

## Repository layout

| Path | Purpose |
|---|---|
| `CLAUDE.md` | Architecture, conventions, and the standing brief for agents |
| `src/kai/` | One package per module; `backend/` wires them together |
| `specs/` | The module specifications, and the order they were built in |
| `docs/` | What each module does, and the measurements behind the decisions |
| `tests/` | One file per module; 83 files, ~1600 tests, `pytest` runs the lot in ~45 s |
| `deploy/` | systemd units, the Ollama container, the GPU watchdog |

## Working on this

Read [CLAUDE.md](CLAUDE.md) first. Two rules matter more than the rest:

- **Secrets never enter git.** Real values live in a gitignored `.env`; only
  `.env.example` is committed.
- **Infrastructure is inspected, never assumed.** Check the live system before
  changing disks, GPU, networking, or services — and ask before changing them.

## License

Not yet chosen.
