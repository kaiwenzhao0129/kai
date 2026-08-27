# Module 16 — Skills

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 6, 17 and 19. A skill contributes tools
and actions, so both registries must exist; and because loading one executes
code, the permission model and the audit log must already be there.

---

This is where Kai becomes extensible without being rewritten.

## The signal that this is due

Kai already has three registries with the same shape:

| registry | holds | added by |
|---|---|---|
| `tools/manager.py` | tools | Module 6 |
| `backend/actions.py` | task actions | Module 17 |
| `brain/adapters/` | model backends | Module 1 |

Every new capability means editing the core in two or three places. A skill is
the bundle: one directory that contributes tools and actions together, declares
what it needs, and can be added or removed without touching anything else.

```
Install the media skill
        ↓
Kai gains search_media(), identify_duplicate()
        ↓
without the core changing
```

## The thing that makes this dangerous

**Loading a skill executes code.** Every other registry in Kai is populated from
source that was reviewed and committed; a skill directory is not. If Kai loads
whatever it finds, then anything able to write a file into that directory has
remote code execution — and after Module 13, that set includes a model with one
level of indirection.

So the module must separate the two operations:

- **Discovery is free.** Reading a manifest tells you a skill exists, what it
  claims to do and what it needs. It runs none of its code.
- **Loading requires being named.** A skill runs only if a human put its name in
  configuration, exactly as `KAI_TOOLS_DANGEROUS` works for tools.

A skill that is present, valid and not enabled must be *visible and inert*.

## Requirements

- A manifest per skill: name, description, version, what it provides, the
  highest permission it uses, what it requires, what it must be configured with.
- Discovery that reads manifests without importing anything.
- Loading, only for skills named in configuration.
- **Refuse to load a skill whose tools exceed the permission it declared.** A
  manifest saying "this only reads" while shipping a tool that writes is the
  single most useful lie to catch.
- Missing dependencies and missing configuration are a clear refusal, not a
  crash at first use.
- One skill failing to load must not stop the others, or the backend.
- Every skill's tools and actions reach the existing registries — no parallel
  execution path, no second permission gate.

## Deliberate non-goals

- **Kai never installs anything.** A skill declares its requirements; Kai checks
  them and refuses if they are missing. Installing packages on a model's behalf
  is a supply-chain hole with a friendly name.
- **No sandboxing.** A loaded skill is in-process and trusted, which is exactly
  why loading requires a human. `docs/governance.md` already declines to pretend
  otherwise.
- **No remote skill registry.** Downloading and running code from the internet
  is not a feature this project wants.

## After completion

- State what a skill can do that the core cannot stop it doing.
- Say what the permission ceiling does and does not verify.
