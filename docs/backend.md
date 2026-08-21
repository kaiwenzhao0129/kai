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

**The backend has no authentication.** It binds to `127.0.0.1` by default, and
anything that can reach it can use the model — and later, the tool system, which
is far more dangerous. `kai-backend` logs a warning if bound to a routable
address.

Before exposing it anywhere, in rough order of value:

1. **Do not.** Reach it over Tailscale, or an SSH tunnel, and keep it loopback.
2. **Add authentication** — a shared token in a header is enough for one user.
3. **Rate limit** — a model endpoint is expensive to call.
4. **Add CORS** deliberately if a browser frontend ever needs it. None is
   configured, so browsers currently cannot call it cross-origin. That is the
   safe default, not an oversight.
5. **Never enable the tool endpoints on a routable bind** without 1-3 first.

## Testing

The backend is tested against a fake brain — no model, no network, no GPU. That
keeps the suite fast and deterministic, and it proves the decoupling is real
rather than merely claimed. See `tests/conftest.py`.

## Known gaps

- **No streaming.** A chat UI wants tokens as they arrive. This needs a
  `stream()` on the brain's adapter protocol first, so it is Module 1 work
  before it is backend work. It is the single biggest gap for Module 3.
- **No authentication** (above).
- **No request IDs**, so logs cannot be correlated across a request.
- **Starlette warns** that its `TestClient` prefers `httpx2` over `httpx`. Only
  affects tests; worth revisiting when `httpx2` is stable.
