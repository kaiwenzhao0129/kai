# Backend

Kai's communication layer. It validates requests, routes them to the module that
owns the work, and normalises the result.

**It contains no AI logic.** No prompt construction, no model selection, no
conversation state. Each of those belongs to a module that owns it, and keeping
them out is what lets the brain be swapped without touching HTTP.

## Running it

```bash
kai-backend            # or: python -m kai.backend
```

Interactive API docs at `http://127.0.0.1:8765/docs`.

| Variable | Default | Meaning |
|---|---|---|
| `KAI_BACKEND_HOST` | `127.0.0.1` | bind address |
| `KAI_BACKEND_PORT` | `8765` | port |

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | liveness. Does **not** touch the model |
| `GET` | `/status` | version, environment, brain, module state |
| `POST` | `/chat` | single-turn completion |
| `POST` | `/chat/stream` | same, streamed as Server-Sent Events |
| `POST` | `/memory/search`, `/memory/store` | **501** — Module 5 |
| `GET`/`POST` | `/tools`, `/tools/execute` | **501** — Module 6 |
| `POST` | `/plan` | **501** — Module 7 |

`/health` is deliberately cheap so a supervisor can poll it without waking the
GPU. `/status` deliberately does reach the backend, because reporting whether
the model actually answers is its job.

## Unbuilt modules return 501, not 404

A 404 says "no such thing". A 501 says "specified, not built" — which is the
truth, and lets the frontend code against a stable shape today:

```json
{
  "error": "ModuleNotReadyError",
  "detail": "The 'memory' module is not implemented yet. See specs/05-memory.md.",
  "hint": "That module is specified but not built yet."
}
```

## Conversations and recall

`POST /chat` takes an optional `conversation_id`. With it, **the server owns the
history**:

```json
{"prompt": "and how much VRAM?", "conversation_id": 3}
```

The backend reads the last 20 turns from memory, calls the brain, and writes
both new turns back. The client sends nothing but a prompt. Sending
`conversation_id` *and* `history` is a 422 — ambiguity about who owns history is
worse than an error.

Without a `conversation_id`, the caller supplies `history` as before.

`recall` (default `true`) puts relevant long-term memories in front of the model
as an extension of the system prompt, never a replacement. The response reports
how many were used:

```json
{"text": "...", "conversation_id": 3, "recalled": 2}
```

This is the backend earning its name. Memory may not import the brain and the
brain may not import memory; joining them is this layer's job, and the
composition lives in one helper so `/chat` and `/chat/stream` cannot drift.

A streamed exchange is recorded **only if it completes**. A failed or abandoned
stream leaves nothing in memory, so a half-answer is never replayed later as
fact.

## Streaming

`POST /chat/stream` takes the same body as `/chat` and returns
`text/event-stream`:

```
event: start
data: {"recalled": 2}

event: token
data: {"text": "A mini"}

event: token
data: {"text": " PC is"}

event: done
data: {"model": "qwen3:14b", "provider": "ollama"}
```

**A failure after generation begins arrives as an `error` event, not an HTTP
status** — the status line is already sent by then:

```
event: error
data: {"error": "AdapterUnavailableError", "detail": "...",
       "hint": "...", "status": 503}
```

Clients must treat `error` as a real failure rather than as content. Input
validation still happens before streaming starts, so a malformed request is a
plain 422.

`X-Accel-Buffering: no` is set so a reverse proxy cannot buffer the response and
deliver everything at the end, which would defeat the point.

On a backend that cannot stream, the whole answer arrives as a single `token`
frame — one client code path either way. `/status` reports `brain_streaming`.

## Errors have one shape

Modules raise domain errors and know nothing about HTTP. `kai/backend/errors.py`
is the single place that translates:

| Error | Status | Meaning |
|---|---|---|
| `BrainTimeoutError` | **504** | model did not answer in time |
| `ModelNotFoundError` | **503** | backend up, model missing |
| `AdapterUnavailableError` | **503** | backend unreachable |
| `ModuleNotReadyError` | **501** | not built yet |
| `ConfigError` | **500** | Kai is misconfigured |
| `BrainError` | **502** | anything else from the model |
| *(validation)* | **422** | FastAPI, before any module is called |

A client can therefore tell "the model is down" from "you sent nonsense" without
parsing prose. 5xx logs at error level, everything else at warning.

## Security

### Authentication

Set `KAI_AUTH_TOKEN` and every endpoint except `/health` requires it:

```bash
python -c 'import secrets; print(secrets.token_urlsafe(32))'
export KAI_AUTH_TOKEN=<that value>
```

```
Authorization: Bearer <KAI_AUTH_TOKEN>
```

A shared token, compared with `secrets.compare_digest` so a wrong guess cannot
be narrowed down by timing. No sessions, no users, no expiry — none of which
this deployment needs, and each of which is a thing to get wrong.

It is enforced by **middleware, not a per-route dependency**. A dependency has
to be remembered on every new endpoint, and the one someone forgets is the one
that matters.

`/health` stays open so a supervisor can poll liveness without holding the
secret. It reveals a version string and nothing else.

### Fail closed

The server **refuses to start** in these combinations, rather than warning:

- `KAI_BACKEND_HOST` is not loopback and `KAI_AUTH_TOKEN` is unset
- tools are enabled on a non-loopback bind without a token

Warning was the old behaviour and it was not enough — nobody reads a log they
never open. A misconfiguration that exposes an unauthenticated model, and now an
unauthenticated *tool system*, should stop the process.

### Still worth doing

1. **Prefer loopback anyway.** Reach it over Tailscale; a token is a second
   line, not a replacement for not being reachable.
2. **Rate limiting** — a model endpoint is expensive to call.
3. **CORS** is unconfigured, so browsers cannot call it cross-origin. That is
   the safe default, not an oversight.

## Testing

The backend is tested against a fake brain — no model, no network, no GPU. That
keeps the suite fast and deterministic, and it proves the decoupling is real
rather than merely claimed. See `tests/conftest.py`.

## Known gaps

- **No authentication** (above).
- **No request IDs**, so logs cannot be correlated across a request.
- **Starlette warns** that its `TestClient` prefers `httpx2` over `httpx`. Only
  affects tests; worth revisiting when `httpx2` is stable.
