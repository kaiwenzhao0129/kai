# The browser surfaces

Five server-rendered pages. No framework, no build step, no npm — f-strings and
`html.escape`, for the reason `console_page.py` gives: a template engine means
template *files*, package data in `pyproject.toml`, and a second way for an
install to be subtly broken.

| page | what it is | may be opened with |
|---|---|---|
| `/login` | exchange a token for a cookie | nothing (it is how you get in) |
| `/chat` | say something to Kai | cookie **or** token |
| `/console` | what is waiting for you, and what Kai is doing | cookie **or** token |
| `/diary` | what Kai wrote about a day | cookie **or** token |
| `/device` | the live activity view | token |

## Two credentials, and why

`auth.py` holds the full argument; the short version is that a header is
unreachable from a phone. Nobody can type `Authorization: Bearer` into a
browser, so the deployment that most wants these pages — bound to the tailnet,
and therefore *required* by `load_config` to carry a token — was the one
deployment that could not open them.

So there is a second, deliberately smaller credential:

- **The token** opens everything, as a `Bearer` header.
- **The cookie** is an HMAC of the token, holds no token, and is restricted to
  `GET`/`HEAD` on the paths in `COOKIE_PATHS`. A stolen cookie reads. It cannot
  chat, run a tool, write a memory, approve a write, or delete a day.

The cookie being *strictly smaller* is the whole point, and every page added to
`COOKIE_PATHS` has to earn it.

## How a page does something

The cookie cannot `POST`, so anything that acts asks for the token itself and
keeps it in `sessionStorage` under `kai-token` — for the browser session only,
shared between `/console` and `/chat`, so you paste it once.

That is why those two pages carry script at all, and it is the only script they
carry. A browser cannot put a header on a form post, so this is not a
preference. Everything a form could do without scripting is still a form.

## Why `/chat` arrives empty

`GET /chat` is the page and `POST /chat` is the API, on one path on purpose:
the verb decides, so "reach Kai" and "speak to Kai" stay two permissions
without a second path existing to keep them apart.

Letting the cookie near a chat page is only defensible while **the HTML
contains no conversation**. It renders none: the shell is served to the cookie,
and every word of every turn is fetched afterwards with the real token. Were
that to change — a transcript rendered server-side "for convenience" — the
small credential would be holding the most personal thing here, and the
argument for scoping it would be gone.

The cost is that reloading loses the transcript. `/memory/conversations/{id}/turns`
has it, and needs the token, as it should.

`/console` is bound the same way: status and pending actions, never memories,
knowledge, the diary or a transcript.

## Reaching it from a phone

The backend binds `127.0.0.1` by default and `config.py` **refuses to start**
on a routable address without a token — twice, and harder if tools are enabled.
Those are errors, not warnings, because nobody reads a warning in a log they
never open.

To reach it over Tailscale:

```
KAI_AUTH_TOKEN=<python -c 'import secrets; print(secrets.token_urlsafe(32))'>
KAI_BACKEND_HOST=<your tailnet address>
```

and allow the port on the `tailscale0` interface only — never on the LAN
interface, which is a different and much larger blast radius. Then open
`http://<tailnet address>:8765/chat`, sign in once at `/login`, and the cookie
lasts thirty days.

## What is not here

**Streaming.** `POST /chat/stream` is Server-Sent Events and `EventSource`
cannot carry a bearer header, so streaming on these pages means reading a
`fetch` body by hand. Worth doing; not worth doing first, because the answer
arriving whole after a visible wait is the same answer.

**Voice.** `POST /chat/voice` transcribes and answers in one round trip and no
browser page calls it.
