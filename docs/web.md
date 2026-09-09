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

## Streaming, and the one turn that cannot

`/chat` streams. `EventSource` cannot carry a bearer header, so the page reads
the `fetch` body and parses the SSE frames itself — `start` carries what could
not be read, `tool` frames say what Kai just did, `token` frames carry text,
`done` names the model and any write it stopped for, and `error` is
a real failure rather than a message, because the status line went out before
generation began.

**Including when tools are on**, since 2026-09-09. It did not used to:
`/chat/stream` had no tool support, so the tick box picked the transport and
letting Kai use tools meant giving up streaming and waiting at a blank box for
the length of the whole loop. The stream runs the agent loop now, emits a
`tool` frame as each read tool finishes, and carries a pending write on `done`.
One door again.

A turn that uses tools spends most of its time *before* the first token, so the
`tool` frames are most of the felt improvement: `ran read_file · secret.md`
appears while the model is still deciding what to say.

Measured on the live page, characters rendered at 500 ms intervals:
`127, 432, 788, 1137, 1492, 1807, 2167`.

## A token pasted into the wrong box

The credential field and the message field sit two inches apart on `/chat`, and
nothing else distinguishes them. On 2026-09-08 a live `KAI_AUTH_TOKEN` was typed
into the message box. It was stored as an ordinary chat turn in plaintext, and
`recall_conversations` later fed it into a model prompt. The token had to be
rotated.

So a message that is *nothing but* one long opaque string is stopped before it
is sent, and offered the box it was meant for — because "I put it in the wrong
field" is the mistake this exists to catch, and the fix the person wanted was
one button away. Nothing reaches the network, so there is no record to regret.

It **asks rather than refuses**. The shape also matches commit SHAs and other
legitimate identifiers, which are ordinary things to paste in this repository,
so there is a "Send it anyway".

Guarding the way *in* rather than redacting on the way out is deliberate.
Redaction cleans up a record that should never have existed; this stops the
record.

The pattern excludes strings that are entirely letters, which is not decoration:
without it, `supercalifragilisticexpialidocious` trips the guard — thirty-four
letters — and a guard that fires on real messages is one people learn to click
past. A `token_urlsafe(32)` is forty-three characters from an alphabet of
sixty-four, so the odds of one being all letters are about one in twenty-five
thousand.

## A trap in `chat_page.py`

`SCRIPT` is JavaScript held in a Python string and **must stay raw**
(`r"""`). An ordinary string lets Python eat the backslash escapes, so a
`'\n\n'` written for JavaScript reaches the browser as a real newline inside
a string literal. That is a SyntaxError, and a SyntaxError kills the *entire*
script — every handler on the page, not just its own line. The symptom is a
chat form that reloads the page instead of sending, which looks like a server
fault and is not one. `test_the_script_keeps_its_javascript_escapes` guards it.

## What is not here

**Voice.** `POST /chat/voice` transcribes and answers in one round trip, and
`faster-whisper` is installed and available on this host — so the capability is
real and unused. The blocker is the browser: `getUserMedia` needs a secure
context, and over plain HTTP on a tailnet address `navigator.mediaDevices` is
simply `undefined`. A microphone here needs HTTPS in front of Kai, which is
what `tailscale serve` is for.
