# Skills

Module 16. Capability Kai gains without the core changing.

Specification: [`specs/16-skills.md`](../specs/16-skills.md).

## Why now

Kai had three registries with the same shape, and every new capability meant
editing the core in two or three places:

| registry | holds | from |
|---|---|---|
| `tools/manager.py` | tools | Module 6 |
| `backend/actions.py` | task actions | Module 17 |
| `brain/adapters/` | model backends | Module 1 |

A skill is the bundle: one directory contributing tools and actions together,
added or removed without touching anything else.

## Discovery is free; loading requires a name

**This is the whole design.** Reading a manifest is safe. Importing a skill is
not — its code runs at import time, before anything can inspect it — and a skill
directory is not reviewed source the way the repository is. If Kai loaded
whatever it found, anything able to write a file there would have code
execution, and after Module 13 that set includes a model with one level of
indirection.

```bash
KAI_SKILLS_PATH=~/kai-skills     # where to look
KAI_SKILLS=media,docker          # what may actually run
```

A skill on the path and not in `KAI_SKILLS` is **visible and inert**: you can
read what it claims to do, what it needs, and what it would add, and none of its
code runs. That is what makes it safe to point Kai at a directory it does not
own.

There is deliberately **no route that enables or reloads a skill**. Enabling one
means running its code; a route that did it would be exactly the hole this
design avoids, reachable by anything that can reach the API. Enabling is a
config edit and a restart.

## A skill

```
media/
   skill.toml
   __init__.py
```

```toml
name = "media"                    # must match the directory
version = "0.1.0"
description = "Search a media library and find likely duplicates. Read-only."
provides = ["search_media", "identify_duplicate"]
max_permission = "read"
requires = []

[settings.library]
description = "Absolute path to the media library to search."
required = true
```

```python
def tools(settings):  # optional
    return [SearchMedia(Path(settings["library"]))]


def actions(settings):  # optional
    return [("tidy_library", tidy)]
```

Both hooks are optional — an actions-only skill should not need an empty
`tools()`.

The manifest name **must match its directory**, because otherwise "enable the
media skill" and "the directory called media" can mean two different things, and
that is a bad property for the only gate between a directory and running its
code.

## The permission ceiling

`max_permission` is a ceiling, not a grant. Kai refuses to load a skill whose
tools exceed what it declared:

```
skill 'liar' did not load: liar: declares max_permission='read' but tool
'delete_everything' is 'dangerous'. Refusing to load a skill that understates
what it does.
```

This is the one lie worth catching cheaply. A manifest is how a person decides
whether to enable something, so a skill describing itself as read-only while
shipping a tool that deletes has misled the only human in the loop.

**What it does not verify:** anything about behaviour. A tool marked `READ` that
quietly writes is not detectable here, and the tool manager cannot see it
either — it trusts the tool's own declaration, exactly as it does for built-ins.
Declaring more than you use is fine; declaring less is refused.

## What a loaded skill can do that Kai cannot stop

Stated plainly, because the spec asks for it.

A loaded skill is **in-process and trusted**. It can read the filesystem, open
sockets, reach into Kai's own objects, and ignore every convention in this
document. `KAI_TOOLS_ALLOWED_PATHS` constrains the built-in file tools because
they choose to honour it; a skill's tools are under no such obligation.

Nothing here closes that, and [`governance.md`](governance.md) already declines
to pretend sandboxing exists. **That is the reason loading requires a person
naming the skill**, rather than a gap to be fixed later.

What a skill *does* inherit, by going into the same registries:

- Its tools meet the same permission gate and the same confirmation tokens.
- Its calls appear in the audit log and count toward the rate limits.
- The emergency stop halts them.

A skill with its own execution path would be a second front door; there isn't
one.

## Failures are visible, not fatal

One broken skill must not stop the others or the backend. Each is attempted
separately and its failure recorded:

| state | meaning |
|---|---|
| `available` | present and valid; not enabled, so not running |
| `loaded` | running, contributing its tools and actions |
| `broken` | enabled, and it did not load. `error` says why |

```bash
curl localhost:8000/skills
curl localhost:8000/skills/media
curl localhost:8000/skills/problems   # directories whose manifest would not parse
```

Every refusal path names what to do: a missing dependency says install it
yourself, a missing setting names the exact environment variable, an enabled
skill that is absent says so rather than staying silent.

## Kai never installs anything

A skill declares `requires` as importable module names. Kai checks them and
refuses to load without them. It does not run `pip`. Installing packages on a
model's behalf is a supply-chain hole with a friendly name.

## Configuration is per-skill

`KAI_SKILL_<NAME>_<KEY>` — so `KAI_SKILL_MEDIA_LIBRARY` reaches the media skill
as `settings["library"]`. Scoped rather than one shared bag, because a skill's
configuration is where its credentials would live and a skill should not be able
to read another's by guessing a key.

## The bundled example

[`skills/media/`](../skills/media/) is a worked example and is deliberately
read-only. `move_media` and `delete_media` are the obvious next tools and are
absent — adding them means raising `max_permission`, which is the moment a
person is asked to think about it again.

```bash
KAI_SKILLS_PATH=./skills KAI_SKILLS=media KAI_SKILL_MEDIA_LIBRARY=/srv/media
```

Its duplicate finder strips release-tag noise, so
`Arrival.2016.1080p.BluRay.x264.mkv` and `Arrival (2016) [WEB-DL].mkv` group
together. Crude on purpose: it produces candidates for a person to review, not
an authority.

## Not done here

- **No sandboxing.** See above; it is a design position, not an omission.
- **No remote skill registry.** Downloading and running code from the internet
  is not a feature this project wants.
- **No hot reload.** Re-importing a module that has already registered tools
  leaves the old ones in place, and a half-swapped skill is harder to reason
  about than a restart.
