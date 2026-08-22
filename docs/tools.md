# Tools

The only path from Kai to real-world actions — and the module where being
careful matters more than being capable.

## The rule

**The AI model never directly controls the computer.**

```
AI  ->  ToolManager  ->  approved functions
```

Nothing in Kai hands a model a callable. A model can, at most, produce the
*name* of a tool and some arguments. The manager decides whether that runs.
`GET /tools` returns descriptions — names, parameters, permission levels — and
`test_listing_exposes_no_callables` asserts nothing invocable is in there.

## Off by default

```bash
KAI_TOOLS_ENABLED=false      # the default
```

This is not timidity. **The backend has no authentication.** An enabled tool
system on a reachable port is an unauthenticated path to your machine. Turning
it on should be a deliberate act by someone who has read this page.

`GET /tools` still works when disabled — knowing what exists is not the same as
being able to run it. `POST /tools/execute` returns **501**.

## Three permission levels

| Level | Meaning | Gate |
|---|---|---|
| `read` | observes only | runs immediately |
| `write` | changes something recoverable | confirmation required |
| `dangerous` | destructive, irreversible or outward-facing | confirmation **and** allow-listed by name |

The level is declared by the tool and enforced by the manager. A tool cannot
grant itself permission, and **the model is never asked what level something
should be** — that would be the model setting its own limits.

## Confirmation is a token, not a flag

A boolean `confirm: true` can be set by whoever is making the call — including a
model that has worked out which field makes the refusal go away. A token cannot:
it has to be *issued* by the manager first, in response to a specific tool and
specific arguments.

```
POST /tools/execute  {"tool": "write_file", "arguments": {...}}
  -> 409 Conflict
     {"confirmation_token": "…", "summary": "Run write_file with path='…'…"}

  [ a human reads the summary and decides ]

POST /tools/execute  {"tool": "write_file", "arguments": {...},
                      "confirmation": "…"}
  -> 200 OK
```

409 rather than 403: the request is not forbidden, it is *incomplete*. Retrying
it unchanged is wrong; retrying with the token is right.

Each token is:

- **single-use** — replaying it is refused
- **bound to exact arguments** by SHA-256 fingerprint, so a token issued to
  write `notes.txt` cannot be used to write `.bashrc`
- **expiring** after five minutes
- **unguessable** — `secrets.token_urlsafe(24)`

Every one of those has a test asserting the refusal.

## Path confinement

File tools may only touch `KAI_TOOLS_ALLOWED_PATHS` (colon-separated, defaults
to the data directory).

`resolve_within()` calls `Path.resolve()` **before** checking, so `..`,
absolute paths and symlinks are all judged by where they actually land. A
symlink inside an allowed directory pointing at `/etc/passwd` resolves to
`/etc/passwd` and is refused — checking the unresolved path is the classic way
this goes wrong, and `test_symlink_escape_is_refused` covers it.

## Unknown arguments are refused, not ignored

Passing an argument a tool does not declare is an error. A silently dropped
argument is how a caller ends up believing it constrained something it did not —
`{"path": "/tmp/x", "readonly": true}` should not quietly write.

## What ships in v1

| Tool | Permission |
|---|---|
| `system_status` | read |
| `disk_usage` | read |
| `list_directory` | read |
| `read_file` | read |
| `write_file` | **write** |

Almost entirely read-only, on purpose. The permission machinery is complete and
tested; the set of things Kai can actually change starts near zero and grows
deliberately. `write_file` exists largely so the confirmation path is exercised
by something real rather than by a test double.

The spec mentions opening applications, controlling Docker and managing a
calendar. None of those are here yet. Each is a decision, not an increment.

## Adding a tool

1. Implement the `Tool` protocol: `name`, `description`, `permission`,
   `parameters`, `run()`.
2. Declare the **honest** permission level. If it deletes, it is `dangerous`.
3. Confine anything touching the filesystem with `resolve_within`.
4. Register it in `kai/tools/builtin/__init__.py`.
5. Write the test that asserts it *refuses* the thing it should refuse.

## Before you enable this

1. **Keep the backend on loopback.** Reach it over Tailscale, never a routable
   bind. Enabling tools on a routable bind without `KAI_AUTH_TOKEN` now refuses
   to start rather than warning.
2. **Set `KAI_AUTH_TOKEN`.** See `docs/backend.md`.
3. **Set `KAI_TOOLS_ALLOWED_PATHS` narrowly.** The default is the data
   directory; it should not be `/`.
4. **Leave the dangerous allow-list empty** unless you have a specific need.

## Known gaps

- **Confirmation proves a *second* request was made, not that a *human* made
  it.** Authentication now proves the caller holds the secret, which is a
  different and weaker claim than "a person looked at this summary".
- **No audit trail.** Executions are logged, but to the process log, not to
  durable storage. Memory would be the obvious home.
- **No rate limiting or timeouts.** A tool that hangs hangs its worker.
- **No sandboxing.** Tools run as the backend's user with its full privileges.
  Confinement is by convention in code, not by the operating system.
- **The model cannot call tools yet.** Nothing connects the brain to the
  manager — deliberately. That wiring is where prompt injection becomes a live
  risk, and it deserves its own design pass.
