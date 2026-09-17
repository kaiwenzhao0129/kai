# Architecture

What Module 0 created, and how the modules that follow attach to it.

## Layout

```
kai/
├── pyproject.toml        packaging, dev tooling, no runtime dependencies
├── .env.example          config keys with empty values (.env is gitignored)
├── src/kai/
│   ├── __main__.py       entry point: `python -m kai`
│   ├── config.py         env -> immutable Config
│   ├── logging.py        one place that configures logging
│   ├── errors.py         KaiError hierarchy
│   └── <module>/         one package per module, currently stubs
├── tests/
└── docs/
```

`src/` layout is deliberate: the package must be installed to be importable, so
tests exercise the real installed package rather than whatever happens to be in
the working directory.

## Three rules the foundation enforces

**1. Configuration is loaded once, at the entry point, and passed down.**
`load_config()` returns a frozen dataclass. Modules receive a `Config`; they do
not read `os.environ` themselves. That makes configuration testable — every test
injects its own environment and never touches the real one.

**2. Logging is configured once, at the entry point.** Modules do
`logger = logging.getLogger(__name__)` and nothing else — no handlers, no levels,
no `basicConfig`. `configure_logging()` is idempotent, so import order cannot
produce duplicate log lines.

**3. Errors inherit from `KaiError`.** A caller can catch one base class. Modules
add subclasses to `errors.py` instead of growing private hierarchies.

## How to add a module

Each module package already exists as a stub whose docstring records its
responsibility, what it must not contain, and which spec defines it. To
implement one:

1. Read its spec in `specs/`, and check the **build-order gate** at the top.
2. Replace the stub's `not_ready()` with the real interface.
3. Accept `Config` as a constructor argument — do not read the environment.
4. Add any new dependency to `pyproject.toml` and justify it in the PR.
5. Add tests under `tests/`.

## What modules may import

```
frontend     ->  backend  (HTTP only)
backend      ->  brain, memory, tools, planner, orchestrator, nodes,
                 router, governance, observability, tasks, skills,
                 knowledge, events, outbound, speech, vision, diary
planner      ->  memory, tools
brain        ->  (nothing but config, logging, errors)
diary        ->  (nothing but config, logging, errors)
orchestrator ->  (nothing but config, logging, errors)
nodes        ->  (nothing but config, logging, errors)
router       ->  nodes
tools        ->  governance  (optional; absent means ungoverned)
governance   ->  observability  (for the trace id only)
observability -> (nothing but config, logging, errors)
tasks        ->  (nothing but config, logging, errors)
skills       ->  tools  (for Permission, to check its own ceiling)
knowledge    ->  (nothing but config, logging, errors)
events       ->  (nothing but config, logging, errors)
outbound     ->  (nothing but config, logging, errors)
vision       ->  (nothing but config, logging, errors)
producers    ->  config, logging  (separate processes, HTTP clients)
```

`diary` is the strictest case: it writes about what memory holds, using the
brain, in personality's voice, and imports none of the three. The material and
the model arrive as callables the backend supplies — the same shape memory uses
for its summariser.

`orchestrator` is the same case one level up. It owns what a *run* is - its
history, the writes it is holding, which transitions are legal - and imports
neither the brain that reasons, the tools that act, nor the planner whose steps
it is working through. `backend/orchestrator.py` holds all four and is the only
thing that does. See [`orchestrator.md`](orchestrator.md).

`tools -> governance` is the one edge that goes the other way round: the gate
asks the policy layer for permission rather than the policy layer reaching into
the gate. It is optional, so a `ToolManager` built without one behaves exactly
as it did before Module 19 - see [`governance.md`](governance.md).

`outbound` is the case where the injected dependency is a *veto*. It takes the
governor as a `Halting` protocol - `stopped`, and what the stop said - so the
emergency switch silences Kai without outbound learning what an audit log is. It
does not import `observability` either: the self-check composes its own
notification in `backend/actions.py`, which is where the two meet. See
[`outbound.md`](outbound.md).

Context assembly is the same shape again: `backend/context.py` reads memory,
knowledge, the planner and the orchestrator at once, so it lives where
composition lives rather than in any of them. See [`context.md`](context.md).

`router` importing `brain` would be the same bug in a new place. It decides
*which* model should answer and must not be able to ask one - see
[`router.md`](router.md).

`brain` importing `memory` would be a bug: the brain must not know that memory
exists. The backend composes them. This is what keeps models swappable.

## The module sequence is complete

Modules 0-31 are built, and v1 is released. "Frozen" does not mean nothing
changes - it means the sequence is finished, and further work is a change to a
released system rather than the next number in a list. A new `specs/NN-*.md`
should now be rare, and only for something that genuinely does not fit any
existing module's responsibility.

The specs stay. They are the record of *why* each part is the shape it is, and
that record is what made Phase 3 possible: six of its nine modules turned out to
be already built, half-built, or blocked on hardware, and it was the specs and
the code - not the roadmap - that said so.

## Deliberate non-choices

**No runtime dependencies.** The foundation is standard library only. FastAPI
arrives with Module 2, PySide6 with Module 3 — each justified where it is needed.
A foundation that already depends on a web framework is not a foundation.

**No `python-dotenv`.** Parsing `KEY=value` is a dozen lines of stdlib.

**No plugin system, no dependency-injection container, no event bus.** These are
the natural things to over-build at this stage. Function arguments are enough
until something proves otherwise.

Re-examined by Module 23 with the whole runtime in view, and the answer is
unchanged. Kai's three publish-subscribe relationships are all a function
argument — the brain's `observer`, the registry's `prober`, memory's `embedder` —
and each is typed and traceable by reading a call site. What would reopen it is
written down in [`specs/23-runtime.md`](../specs/23-runtime.md): a producer that
must not know its consumers, plus more than one consumer that can appear at
runtime. A skill reacting to something the core does would qualify. Nothing does
yet.

The plugin system did arrive, as Module 16 — a skill contributes tools and
actions into the existing registries rather than into a new mechanism, which is
why it needed no framework.

## Technical debt introduced

Named honestly, so it is a decision rather than a surprise:

- ~~**No CI.**~~ Resolved. `.github/workflows/ci.yml` runs `ruff check`,
  `ruff format --check`, `mypy` and `pytest` on 3.12 and 3.13, plus a headless
  Qt job. All four are separate steps because they fail independently.
- ~~**No type checking.**~~ Resolved, and it paid for itself immediately — see
  below.
- ~~**`Config` is flat.**~~ Resolved. It is nested sections now, one per module.
- ~~**Stub packages are near-identical.**~~ Moot. Only `vision` is still a stub.
- ~~**The dev VM has no `python3-venv`.**~~ **Moot since 2026-09-05** — the dev
  VM was retired and development moved to the host. The prerequisite itself
  still bites on a fresh machine, and `README.md` now documents it:
  `sudo apt install python3.14-venv` before the first `python3 -m venv`.

## What type checking found

Worth recording, because "the annotations were already there" is the argument
for not bothering.

**Two protocols required members their own docstrings called optional.**
`Adapter` declared `stream`, `embed` and `warm` while documenting that "an
adapter that cannot stream should not define this" — so `EchoAdapter` had never
structurally matched `Adapter` at all, and the `supports_*` helpers existed
precisely because somebody knew. `Tool` acquired the same flaw a fortnight later
when `target` was added for conflicting-write detection: every READ tool
silently stopped matching. Both are now split into a required surface and
separate optional protocols, and the `supports_*` helpers are `TypeGuard`s so a
caller that asks the question may use the answer.

**A protocol attribute is mutable, and mutable means invariant.** `Tool`
declared `parameters: tuple[Parameter, ...]`; a tool with one parameter has type
`tuple[Parameter]`, which is not the same type. They are read-only properties
now, which is also what they should always have been — nothing reassigns a
tool's description of itself.

**`list` was shadowed in every class with a `list()` method.** `-> list[Node]`
inside `Registry` resolved to the method, not the builtin. Harmless at runtime,
meaningless to a reader, and now written `builtins.list[Node]`.

**Invariants living in constructors are invisible.** `Schedule.__post_init__`
guarantees that an `every` schedule has an interval, so every use was written as
if it might be `None` while knowing it could not be. They are accessors now, and
the guarantee sits where the reader is.

**NULL handling was assumed rather than stated.** `int(cursor.lastrowid)` where
`None` means the insert did not happen; NOT NULL columns parsed through a helper
that admits `None`. Both are explicit, and making them explicit immediately
caught two columns that really are nullable and had been converted by mistake.

It is deliberately not `--strict`. Kai is built on injected callables, and
`disallow_untyped_defs` on those boundaries would demand a Protocol per callback
for no benefit.
