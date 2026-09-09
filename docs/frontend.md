# Desktop interface

A PySide6 window that talks to the backend and nothing else.

It is not the only way in. The browser surfaces — including `/chat`, which
is the one a phone can reach — are in [`web.md`](web.md).

## Running it

```bash
pip install -e ".[desktop]"     # PySide6 is an extra, not a base dependency
kai-backend &                   # the UI needs something to talk to
kai-desktop
```

It connects to `KAI_CLIENT_BASE_URL`, falling back to
`KAI_BACKEND_HOST`/`KAI_BACKEND_PORT` — so on one machine, with one interface,
the two still agree by construction and nothing needs setting.

They stopped agreeing on 2026-09-08, when the backend bound a tailnet address
so Kai could be reached from a phone. `kai-desktop` went on asking
`127.0.0.1:8765`, a port that no longer existed. Pointing the client at the
tailnet by setting `KAI_BACKEND_HOST` in its environment is not the fix: that
variable decides where the *server* binds, and a routable host with no token is
a hard `ConfigError` — deliberately, so that combination cannot be reached by
accident. Hence a separate answer to a separate question.

If the backend requires a token, the client needs it too:

```bash
KAI_CLIENT_BASE_URL=http://100.68.170.10:8765 KAI_AUTH_TOKEN=… kai-desktop
```

## What it contains, and what it must not

It owns **user interaction only**. No AI logic, no memory logic, no database
access, no tool execution.

Every network call lives in `client.py`. Widgets receive plain Python objects
and never see HTTP. That is what makes the boundary real rather than
aspirational — a widget *cannot* call the model, because it has no way to.

```
window.py      assembles widgets, owns display state
client.py      the only file that speaks HTTP
workers.py     QThreads, so the UI never blocks
widgets/       one file per component
```

## Streaming without freezing the window

Qt paints on one thread and repaints only when that thread is idle. A network
call on it freezes the window — and for a streaming response that would discard
the entire benefit, since the answer would appear all at once at the end anyway.

So every backend call runs on a `QThread` and reports back through signals:

```
StreamWorker.fragment  ->  bubble.append(text)
StreamWorker.failed    ->  error bubble + status refresh
StreamWorker.finished_ok -> commit the turn to history
```

**Stop is cooperative.** `cancel()` sets a flag checked between fragments rather
than terminating the thread, because killing a thread mid-read leaves the socket
in an undefined state.

## Errors are visible, not silent

A failed generation becomes a red bubble carrying the backend's `detail` and
`hint`. If nothing had been generated yet, the empty assistant bubble is reused
rather than leaving a blank turn in the transcript.

The client raises on an SSE `error` event rather than yielding it, so a dead
backend can never be mistaken for a short answer.

## Connection status is measured, not assumed

The indicator polls `/status` every 15 seconds on a worker thread:

| State | Meaning |
|---|---|
| green | backend up, model reachable |
| amber | backend up, **model** unreachable |
| red | backend unreachable |
| blue | generating |

Amber matters: "Ollama is down" and "the backend is down" are different problems
with different fixes, and the UI should not blur them.

## History lives in the backend

The window holds *display* state and nothing else. On launch it asks the backend
for a `conversation_id` and passes it with each message; the server reads the
history from memory, replays it to the model, and records both turns.

If that request fails the window still works — it sends no conversation id, so
Kai answers without remembering, and the indicator turns amber. A backend that
is down should degrade the app, not prevent it opening.

## Testing

Widget and window tests run headlessly under Qt's `offscreen` platform, so the
suite needs no display and runs in CI. `client.py` is tested with an injected
opener — no Qt, no network. An end-to-end check drives the real `MainWindow`
against a live backend and asserts fragments arrive incrementally.

## Designed for, but not yet built

The spec asks that these fit later without rework:

- **Voice visualisation** — a widget above the input bar; Module 4 supplies the
  audio level signal.
- **Camera display** — a panel beside the chat view; Module 8.
- **Avatar** — the status area is deliberately a widget, not a label, so it can
  be replaced wholesale.
- **Notifications** — Qt's system tray, driven by backend events.

## Known gaps

- **No settings panel yet.** Configuration is environment variables; a panel
  that writes `.env` is the obvious next step and the spec asks for one.
- **No markdown or code rendering** — answers are plain text. A model that
  returns code will look poor.
- **The transcript is not reloaded on launch.** The conversation persists
  server-side, but the window starts a new one each time rather than showing
  what was said before. The endpoint to fetch it exists.
- **No retry** on a failed send; the user retypes.
