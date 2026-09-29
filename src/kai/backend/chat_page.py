"""A page you can say something on.

Four HTML pages existed before this one — `/login`, `/device`, `/console`,
`/diary` — and not one of them let you talk to Kai. Chat was JSON only, and a
browser cannot put an `Authorization` header on a form post or in the URL bar,
so the surface a phone can actually reach was a Kai you could *watch* and not
speak to. Exposing the backend on the tailnet without this would have delivered
exactly that.

Same trade as `console_page.py`, and the same reason: f-strings and
`html.escape`, no template engine, no framework, no build step. A template
engine means template *files*, package data in `pyproject.toml`, and a second
way for an install to be subtly broken.

## Why the page arrives empty

`GET /chat` is reachable with the diary cookie; `POST /chat` is not, because the
cookie is restricted to `GET` and `HEAD`. That split is what makes adding this
page to `COOKIE_PATHS` defensible, and it only holds while **the HTML contains
no conversation**. Nothing here is rendered from memory: the shell is served to
the cookie, and every word of every turn is fetched afterwards with the real
token. So the weaker credential buys an empty page, which is precisely the
property `auth.py` set out to keep when it introduced a second credential — *"a
strictly smaller credential"* — and the thing a chat page could most easily
destroy.

It also means the transcript is not restorable by reloading, which is a real
cost and the honest one to pay. `/memory/conversations` holds the history and
needs the token, as it should — and the page asks it for a conversation before
the first message, because `POST /chat` echoes the id it is given rather than
minting one. A client that waits to be handed an id is never handed one, and
answers every message having forgotten the last.

## Streaming, and the one turn that cannot

Answers arrive as they are written. `EventSource` cannot carry a bearer header,
so this reads the `fetch` body itself and parses the frames by hand — about
twenty lines, and the alternative was a ten-second blank rectangle.

**Except when tools are on.** `POST /chat/stream` has no tool support: it takes
no manager, builds a `Question` without `use_tools`, and its `done` frame has
nowhere to put a `pending_tool`. Streaming a turn that asked for tools would
silently answer as though tools had never been requested — worse than waiting,
because nothing about the reply would say so. So the tick box picks the
transport, and the page says which one it used rather than leaving somebody to
wonder why one answer streamed and the next did not.

## A token pasted into the wrong box

The credential field and the message field sit two inches apart here, and
nothing else distinguishes them. On 2026-09-08 a live `KAI_AUTH_TOKEN` was
typed into the message box, stored as an ordinary chat turn in plaintext, and
retrieved months' worth of conversations later by `recall_conversations`, which
fed it into a model prompt. The token had to be rotated.

So a message that is *nothing but* one long opaque string is stopped before it
is sent. It asks rather than refuses, because the shape also matches commit
SHAs and other legitimate identifiers - and the first thing it offers is the
token box, because "I put it in the wrong field" is the mistake it exists to
catch. Nothing reaches the network, so nothing is stored to regret.

Guarding the way *in* rather than redacting on the way out is the deliberate
choice. Redaction cleans up a record that should never have existed; this stops
the record.

## What it does not do

**Voice.** `POST /chat/voice` transcribes and answers in one round trip, and
`getUserMedia` needs a secure context. Over plain HTTP on a tailnet address
`navigator.mediaDevices` is simply `undefined`, so the microphone is not a
thing this page can offer until there is HTTPS in front of it — `tailscale
serve` is the intended answer. Nothing here pretends otherwise.
"""

from __future__ import annotations

from html import escape

STYLE = """
:root {
  color-scheme: light dark;
  --bg: #fbfaf7;
  --card: #ffffff;
  --ink: #1e1c1a;
  --muted: #6d675f;
  --rule: #e2ddd4;
  --waiting: #b5761f;
  --bad: #a8402f;
  --accent: #2c6ea8;
  --mine: #eef3f8;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #16150f;
    --card: #1f1e17;
    --ink: #ece7dc;
    --muted: #9a938a;
    --rule: #322f26;
    --mine: #23262b;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font: 16px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif;
  /* The composer is fixed to the bottom, so the transcript needs room to
     scroll clear of it - and on a phone, clear of the home indicator too. */
  padding: 1rem 1rem calc(9rem + env(safe-area-inset-bottom));
  max-width: 44rem;
  margin: 0 auto;
}
h1 { font-size: 1.15rem; margin: 0 0 0.15rem; }
.sub { color: var(--muted); font-size: 0.85rem; margin: 0 0 1rem; }
a { color: var(--accent); }

label.token { display: block; margin: 0 0 1rem; font-size: 0.85rem;
  color: var(--muted); }
label.token input {
  display: block; width: 100%; margin-top: 0.3rem; padding: 0.55rem 0.6rem;
  font: inherit; border: 1px solid var(--rule); border-radius: 8px;
  background: var(--card); color: var(--ink);
}
label.token.have { display: none; }

.turn { margin: 0 0 1rem; }
.bubble {
  padding: 0.6rem 0.8rem; border-radius: 12px; background: var(--card);
  border: 1px solid var(--rule); white-space: pre-wrap; overflow-wrap: anywhere;
}
.turn.you .bubble { background: var(--mine); }
.who { font-size: 0.75rem; color: var(--muted); margin: 0 0 0.2rem; }
.meta { font-size: 0.75rem; color: var(--muted); margin: 0.25rem 0 0; }
.degraded {
  font-size: 0.8rem; color: var(--waiting); margin: 0.3rem 0 0;
  border-left: 3px solid var(--waiting); padding-left: 0.5rem;
}
.failed .bubble { border-color: var(--bad); color: var(--bad); }

/* A write Kai wants to make. Deliberately loud, and hidden until there is one:
   a confirmation that is always on screen is one people learn to click past. */
.pending {
  margin: 0.5rem 0 0; padding: 0.7rem 0.8rem; border-radius: 12px;
  background: rgba(181, 118, 31, 0.12); border: 1px solid var(--waiting);
}
.pending .what { font-weight: 600; }
.caught {
  margin: 0 0 1rem; padding: 0.75rem 0.9rem; border-radius: 12px;
  background: rgba(168, 64, 47, 0.10); border: 1px solid var(--bad);
}
.caught .what { font-weight: 600; color: var(--bad); }
.caught .summary { font-size: 0.88rem; margin: 0.3rem 0 0.7rem; }
.caught button { margin-right: 0.4rem; }
.ran {
  font-family: ui-monospace, "SF Mono", Menlo, monospace;
  font-size: 0.78rem; color: var(--muted); margin: 0 0 0.25rem;
  overflow-wrap: anywhere;
}
.plan {
  margin: 0.5rem 0 0; padding: 0.7rem 0.8rem; border-radius: 12px;
  background: var(--card); border: 1px solid var(--rule);
}
.plan .what { font-weight: 600; }
.plan ol { margin: 0.4rem 0 0.3rem; padding-left: 1.2rem; }
.plan li { margin: 0.15rem 0; }
.pending .summary { font-size: 0.85rem; margin: 0.25rem 0 0.6rem;
  overflow-wrap: anywhere; }
.pending button { margin-right: 0.4rem; }

form.composer {
  position: fixed; left: 0; right: 0; bottom: 0;
  padding: 0.7rem 1rem calc(0.7rem + env(safe-area-inset-bottom));
  background: var(--bg); border-top: 1px solid var(--rule);
}
form.composer .row { display: flex; gap: 0.5rem; max-width: 44rem;
  margin: 0 auto; }
textarea {
  flex: 1; resize: none; font: inherit; padding: 0.6rem;
  border: 1px solid var(--rule); border-radius: 10px;
  background: var(--card); color: var(--ink); min-height: 2.9rem;
}
button {
  font: inherit; padding: 0.55rem 0.9rem; border-radius: 10px;
  border: 1px solid var(--rule); background: var(--card); color: var(--ink);
  cursor: pointer;
}
button.send { background: var(--accent); border-color: var(--accent);
  color: #fff; }
button:disabled { opacity: 0.5; cursor: default; }
.opts { max-width: 44rem; margin: 0.4rem auto 0; font-size: 0.8rem;
  color: var(--muted); display: flex; gap: 1rem; align-items: center; }
.noscript { color: var(--bad); }
"""

# The whole page is this script, which is the opposite of every other page here
# and is stated rather than hidden. Talking to Kai means POSTing with a bearer
# header, and a browser cannot put a header on a form post - the same constraint
# that gave the console its one script. Everything a form could do without
# scripting, this page genuinely cannot.
# Raw, and it must stay raw. This is JavaScript held in a Python string, so an
# ordinary string literal here would let Python eat the backslash escapes: a
# `'\n\n'` written for JavaScript arrives in the browser as a real newline
# inside a string literal, which is a SyntaxError - and a SyntaxError kills the
# whole script, every handler on the page, not just its own line. The symptom
# is a chat form that reloads the page instead of sending, which looks like a
# server fault and is not one. `test_the_script_keeps_its_javascript_escapes`
# is the guard.
SCRIPT = r"""
const KEY = 'kai-token';   // shared with /console: paste once, both work
let conversation = null;

// What is typed now wins over what was stored earlier. The other way round -
// which this did - makes a wrong token permanent: it is saved on the first
// attempt, the field hides itself on the next load because something is
// stored, and retyping it changes nothing. There is then no way back except
// the developer console, which is not a recovery path.
//
// Trimmed, and a `KAI_AUTH_TOKEN=` prefix dropped, because the documented way
// to read the token is `grep KAI_AUTH_TOKEN ~/kai/app/.env` and that prints
// the whole line. Telling somebody to copy a line and then rejecting them for
// copying the line is a bad trade against two lines of code.
function token() {
  const field = document.getElementById('token');
  const typed = ((field && field.value) || '')
    .trim().replace(/^KAI_AUTH_TOKEN=/, '');
  if (typed) {
    sessionStorage.setItem(KEY, typed);
    return typed;
  }
  return sessionStorage.getItem(KEY) || '';
}

// A rejected token must not stay in the way. Forgetting it and bringing the
// field back is the difference between "try again" and "clear your browser
// storage", which nobody on a phone is going to do.
function forgetToken() {
  try { sessionStorage.removeItem(KEY); } catch (error) { /* private mode */ }
  const label = document.querySelector('label.token');
  if (label) label.classList.remove('have');
  const field = document.getElementById('token');
  if (field) { field.value = ''; field.focus(); }
}

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

function turn(who, cls) {
  const wrap = el('div', 'turn ' + cls);
  wrap.appendChild(el('p', 'who', who));
  wrap.appendChild(el('div', 'bubble'));
  document.getElementById('log').appendChild(wrap);
  wrap.scrollIntoView({block: 'end'});
  return wrap;
}

// A write Kai stopped for. `pending_tool` carries no token - `agent.run` under
// WritePolicy.STOP returns before proposing anything - so approving here mints
// one and spends it, which is only ever done from this click. Declining sends
// nothing, because there is nothing issued to take back.
function offer(wrap, pending) {
  const box = el('div', 'pending');
  box.appendChild(el('p', 'what',
    'Kai wants to run ' + pending.tool + ' (' + (pending.permission || '') + ')'));
  box.appendChild(el('p', 'summary', pending.summary || ''));
  const yes = el('button', 'go', 'Approve');
  const no = el('button', null, 'Decline');
  const said = el('span', 'meta', '');
  box.append(yes, no, said);
  wrap.appendChild(box);

  no.addEventListener('click', () => { box.remove(); });
  yes.addEventListener('click', async () => {
    yes.disabled = no.disabled = true;
    said.textContent = ' running...';
    try {
      const first = await call('/tools/execute',
        {tool: pending.tool, arguments: pending.arguments});
      if (first.status !== 409) {
        said.textContent = ' ' + await why(first.response,
          'refused (' + first.status + ')');
        return;
      }
      const body = await first.response.json();
      const second = await call('/tools/execute', {
        tool: pending.tool, arguments: pending.arguments,
        confirmation: body.confirmation_token,
      });
      said.textContent = second.status === 200
        ? ' done'
        : ' ' + await why(second.response, 'failed (' + second.status + ')');
    } catch (error) {
      said.textContent = ' ' + error;
    }
  });
}

// The header is omitted rather than sent empty when there is no token, because
// a backend bound to loopback is allowed to have none - `load_config` only
// insists on one for a routable address - and that is the deployment this page
// was first opened on. A UI that demands a credential the server never asked
// for locks you out of your own machine.
// The server says why in `detail`. A bare status code sends somebody to the
// journal to find out what a 422 was about, when the answer - "path is outside
// the allowed directories" - was already in the response body.
// A plan Kai drafted and did not start. `propose_plan` is a READ tool, so it
// runs without asking and produces no prose - `answer.text` is empty and the
// page said "(nothing)" while the plan sat in `proposed_plan`, unread. Found by
// asking Kai to plan something on the live page.
//
// Starting it is `POST /runs`, by a person, which this deliberately does not
// offer: the run would queue writes, and the place to answer those is the
// console, where the whole batch is visible at once.
function drew(wrap, plan) {
  const box = el('div', 'plan');
  box.appendChild(el('p', 'what', 'A plan, not started: ' + (plan.goal || '')));
  const steps = el('ol');
  (plan.steps || []).forEach((step) => {
    steps.appendChild(el('li', null,
      typeof step === 'string' ? step : (step.description || JSON.stringify(step))));
  });
  box.appendChild(steps);
  box.appendChild(el('p', 'meta',
    'Nothing has happened. Start it from the console if you want it run.'));
  wrap.appendChild(box);
}

async function why(response, fallback) {
  try {
    const body = await response.json();
    return body.detail || fallback;
  } catch (error) {
    return fallback;
  }
}

async function call(path, payload) {
  const headers = {'content-type': 'application/json'};
  const t = token();
  if (t) headers['authorization'] = 'Bearer ' + t;
  const response = await fetch(path, {
    method: 'POST', headers, body: JSON.stringify(payload),
  });
  return {status: response.status, response};
}

// `POST /chat` echoes back the conversation id it was given; it does not create
// one. So a client that waits for the server to hand it an id never gets one,
// every turn is the first turn, and Kai answers each message having forgotten
// the last - which is what this page did until somebody asked it a second
// question. The id has to be asked for, once, before the first message.
async function conversationId() {
  if (conversation !== null) return conversation;
  const started = await call('/memory/conversations', {});
  if (started.status !== 200) return null;   // answer anyway, without history
  conversation = (await started.response.json()).id;
  return conversation;
}

// SSE, parsed by hand. `EventSource` would do this for us and cannot send an
// Authorization header, which is the whole reason the page holds a token at
// all. Frames are "event: NAME\ndata: JSON" separated by a blank line, so the
// buffer is split on that and never on a newline - a JSON payload contains
// them, and splitting per line would cut an answer in half.
// Returns the rest of the buffer, so the caller keeps a partial frame for the
// next chunk rather than throwing away a half-arrived token.
async function readStream(response, wrap, bubble) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let first = true;
  let failure = null;
  const shown = new Set();

  const degrade = (lines) => (lines || []).forEach((line) => {
    if (shown.has(line)) return;
    shown.add(line);
    wrap.appendChild(el('p', 'degraded', line));
  });

  for (;;) {
    const {value, done} = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, {stream: true});
    let cut;
    while ((cut = buffer.indexOf('\n\n')) !== -1) {
      const raw = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      let name = 'message';
      let payload = '';
      for (const line of raw.split('\n')) {
        if (line.startsWith('event: ')) name = line.slice(7);
        else if (line.startsWith('data: ')) payload += line.slice(6);
      }
      if (!payload) continue;
      let data;
      try { data = JSON.parse(payload); } catch (error) { continue; }

      if (name === 'start') {
        // What could not be *read* is known before a single token, so it is
        // said while the answer is still arriving rather than after it.
        degrade(data.degraded);
      } else if (name === 'token') {
        if (first) { bubble.textContent = ''; first = false; }
        bubble.textContent += data.text || '';
        wrap.scrollIntoView({block: 'end'});
      } else if (name === 'tool') {
        // Replaces the "thinking..." placeholder rather than joining the
        // answer: this is what Kai did, not what Kai said.
        const line = el('p', 'ran', 'ran ' + data.tool
          + (data.arguments && Object.keys(data.arguments).length
            ? ' \u00b7 ' + Object.values(data.arguments).map(String)
                .join(', ').slice(0, 80)
            : ''));
        wrap.insertBefore(line, bubble);
        if (first) bubble.textContent = 'working...';
        wrap.scrollIntoView({block: 'end'});
      } else if (name === 'error') {
        // The status line went out before generation began, so a failure
        // arrives in the body. It is a failure, not a message.
        failure = data.detail || data.error || 'the stream failed';
      } else if (name === 'done') {
        const bits = [data.model].filter(Boolean);
        if (bits.length) wrap.appendChild(el('p', 'meta', bits.join(' \u00b7 ')));
        degrade(data.degraded);
        // A turn that stopped for confirmation carries no answer, because
        // there is no answer yet - the work is waiting on a person. Rendering
        // that as an empty reply reads as a failure, when what happened is the
        // safety model doing its job and saying so.
        if (first) {
          bubble.textContent = data.pending_tool
            ? 'Stopped to ask you about this first.'
            : data.proposed_plan ? 'Here is what I would do.' : '(nothing)';
          first = false;
        }
        if (data.proposed_plan) drew(wrap, data.proposed_plan);
        if (data.pending_tool) offer(wrap, data.pending_tool);
      }
    }
  }
  if (failure !== null) {
    wrap.className = 'turn failed';
    bubble.textContent = failure;
  } else if (first) {
    // No tokens and no `done` frame: the stream ended without saying so.
    bubble.textContent = '(nothing)';
  }
}

async function send(text) {
  const box = document.getElementById('prompt');
  turn('you', 'you').querySelector('.bubble').textContent = text;
  box.value = '';
  const wrap = turn('Kai', 'kai');
  const bubble = wrap.querySelector('.bubble');
  bubble.textContent = 'thinking...';

  // One transport now. `/chat/stream` runs the agent loop, reports each tool
  // as it finishes, and carries a pending write on its `done` frame - so
  // ticking "let Kai use tools" no longer means giving up streaming and
  // waiting at a blank box for the length of the whole loop.
  const payload = {
    prompt: text,
    conversation_id: await conversationId(),
    use_tools: document.getElementById('tools').checked,
  };

  let result;
  try {
    result = await call('/chat/stream', payload);
  } catch (error) {
    wrap.className = 'turn failed';
    bubble.textContent = 'could not reach Kai: ' + error;
    return;
  }
  if (result.status !== 200) {
    wrap.className = 'turn failed';
    // 401 is the common one and a useless message is the expensive one: people
    // retype a prompt for ten minutes before suspecting the credential. The
    // two 401s are different problems and get different sentences.
    if (result.status === 401) {
      const had = !!token();
      forgetToken();
      bubble.textContent = had
        ? 'That token was not accepted. The box is back \u2014 paste just the '
          + 'value, without the KAI_AUTH_TOKEN= part.'
        : 'Paste your token first.';
    } else {
      bubble.textContent = 'Kai answered ' + result.status + '.';
    }
    return;
  }

  await readStream(result.response, wrap, bubble);
  wrap.scrollIntoView({block: 'end'});
}

// A message that is nothing but one long opaque string is far more likely to be
// a credential pasted into the wrong box than something somebody meant to say.
// The two boxes sit two inches apart on this page and nothing else distinguishes
// them, which is how a live token ended up stored as an ordinary chat message,
// in plaintext, retrievable months later by `recall_conversations`.
//
// The `(?![A-Za-z]+$)` is not decoration: without it a long enough ordinary
// word trips the guard - "supercalifragilisticexpialidocious" is thirty-four
// letters - and a guard that fires on real messages is one people learn to
// click past. `token_urlsafe(32)` is forty-three characters drawn from an
// alphabet of sixty-four, so the odds of one being all letters are about one in
// twenty-five thousand.
//
// Deliberately not a silent refusal. The shape still matches commit SHAs and
// other legitimate opaque identifiers, which are ordinary things to ask about
// in this repository, so this asks instead of deciding - and the first thing it
// offers is the box the value was meant for, because "I put it in the wrong
// field" is the mistake this exists to catch.
const CREDENTIAL = /^(?:KAI_AUTH_TOKEN=)?(?![A-Za-z]+$)[A-Za-z0-9_-]{32,}$/;

function caught(text) {
  const bare = text.trim();
  if (!CREDENTIAL.test(bare)) return false;

  const value = bare.replace(/^KAI_AUTH_TOKEN=/, '');
  const mine = value === sessionStorage.getItem(KEY);

  const box = el('div', 'caught');
  box.appendChild(el('p', 'what', mine
    ? 'That is your access token. Nothing was sent.'
    : 'That looks like a credential, not a message. Nothing was sent.'));
  box.appendChild(el('p', 'summary',
    'A message is stored for good and can be read back later, so a token '
    + 'pasted here outlives the mistake. Did you mean the token box above?'));

  const use = el('button', 'go', 'Use it as my token');
  const anyway = el('button', null, 'Send it anyway');
  box.append(use, anyway);
  document.getElementById('log').appendChild(box);
  box.scrollIntoView({block: 'end'});

  use.addEventListener('click', () => {
    const field = document.getElementById('token');
    if (field) field.value = value;
    token();                    // stores it, trimmed and un-prefixed
    document.querySelector('label.token').classList.add('have');
    document.getElementById('prompt').value = '';
    box.remove();
  });
  anyway.addEventListener('click', () => {
    box.remove();
    send(bare);
  });
  return true;
}

document.addEventListener('DOMContentLoaded', () => {
  if (sessionStorage.getItem(KEY)) {
    document.querySelector('label.token').classList.add('have');
  }
  const form = document.getElementById('composer');
  const box = document.getElementById('prompt');
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const text = box.value.trim();
    if (!text) return;
    // Checked before anything is sent or rendered, so a credential never
    // reaches the network and never reaches the transcript.
    if (caught(text)) return;
    send(text);
  });
  // Enter sends, shift+Enter makes a paragraph. Not on a touch keyboard,
  // where Enter is the only way to type a newline and there is no shift to
  // hold - so there, the button is the way to send.
  box.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey && !matchMedia(
        '(pointer: coarse)').matches) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
});
"""


def render(name: str, tools_enabled: bool) -> str:
    """The shell. No conversation, by design — see the module docstring."""
    who = escape(name or "Kai")
    off = "" if tools_enabled else " disabled"
    note = "" if tools_enabled else " (disabled on this host)"
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>Talk to {who}</title><style>{STYLE}</style></head><body>"
        f"<h1>{who}</h1>"
        "<p class='sub'>Nothing here is saved in the page. "
        "<a href='/'>Kai</a> &middot; <a href='/console'>Console</a> &middot; "
        "<a href='/diary'>Diary</a></p>"
        "<label class='token' for='token'>Your token. Kept for this browser "
        "session only, and shared with the console."
        "<input id='token' type='password' autocomplete='off' "
        "placeholder='Bearer token'></label>"
        "<div id='log'></div>"
        "<form class='composer' id='composer'>"
        "<div class='row'>"
        "<textarea id='prompt' rows='1' placeholder='Say something'></textarea>"
        "<button class='send' type='submit'>Send</button>"
        "</div>"
        "<div class='opts'>"
        "<label><input type='checkbox' id='tools'"
        f"{off}> Let Kai use tools{note}</label>"
        "</div>"
        "</form>"
        "<noscript><p class='noscript'>This page needs JavaScript: talking to "
        "Kai means sending a token as a header, and a browser cannot put a "
        "header on a form post.</p></noscript>"
        f"<script>{SCRIPT}</script>"
        "</body></html>"
    )


__all__ = ["render", "STYLE", "SCRIPT"]
