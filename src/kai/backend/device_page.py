"""The device state as a page you can watch.

The first consumer of the bus, and deliberately the dullest one. It is not the
avatar - it draws no character, has no opinion about how a mood should look, and
will not be what ships on the device. It exists for two reasons.

The bus argues that a device with no visible state is unusable. That argument
applies to the bus itself: a stream of frames nobody can see is exactly as hard
to debug as a light that never comes on. This makes it visible.

And it is the only thing that exercises `/device/stream` over real HTTP. The
tests drive the generator directly, because `TestClient` serialises requests
through one portal and deadlocks on an open stream - so until something opened
the stream against a running server, "server-sent events work" was an
assumption. Now it is a page you can look at.

Rendered with f-strings and `html.escape`, following `kai/diary/page.py`: no
template engine, because a template engine means template *files*, package data
in `pyproject.toml`, and a second way for an install to be subtly broken.
"""

from __future__ import annotations

from html import escape

STYLE = """
:root {
  color-scheme: light dark;
  --bg: #fbfaf7;
  --ink: #1e1c1a;
  --muted: #6d675f;
  --rule: #e2ddd4;
  --idle: #8b8578;
  --listening: #2f7d63;
  --thinking: #b5761f;
  --speaking: #2c6ea8;
  --dead: #a8402f;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #14130f;
    --ink: #ece7dd;
    --muted: #9a938a;
    --rule: #2b2924;
    --idle: #7d776b;
    --listening: #5cbb98;
    --thinking: #e0a040;
    --speaking: #6aa9de;
    --dead: #e0705c;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0;
  min-height: 100vh;
  display: grid;
  place-items: center;
  background: var(--bg);
  color: var(--ink);
  font-family: ui-monospace, "SF Mono", Menlo, monospace;
}
main { width: min(34rem, 92vw); padding: 2rem 0 3rem; }
h1 {
  font-size: .7rem;
  letter-spacing: .18em;
  text-transform: uppercase;
  color: var(--muted);
  font-weight: 500;
  margin: 0 0 1.5rem;
}
#activity {
  font-size: clamp(2.5rem, 11vw, 4.5rem);
  line-height: 1;
  letter-spacing: -.03em;
  font-weight: 600;
  margin: 0;
  transition: color 180ms ease-out;
  color: var(--idle);
}
#activity[data-a="listening"] { color: var(--listening); }
#activity[data-a="thinking"]  { color: var(--thinking); }
#activity[data-a="speaking"]  { color: var(--speaking); }
#activity[data-dead="yes"]    { color: var(--dead); }
#emotion { color: var(--muted); margin: .4rem 0 2rem; font-size: .95rem; }
.field {
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  padding: .55rem 0;
  border-top: 1px solid var(--rule);
  font-size: .82rem;
}
.field span:first-child { color: var(--muted); letter-spacing: .06em; }
.field span:last-child { font-variant-numeric: tabular-nums; }
#gazebox {
  position: relative;
  height: 9rem;
  margin: 1.6rem 0 .4rem;
  border: 1px solid var(--rule);
  border-radius: .4rem;
  overflow: hidden;
}
#gazebox::before, #gazebox::after {
  content: "";
  position: absolute;
  background: var(--rule);
}
#gazebox::before { left: 50%; top: 0; bottom: 0; width: 1px; }
#gazebox::after { top: 50%; left: 0; right: 0; height: 1px; }
#pupil {
  position: absolute;
  width: .85rem;
  height: .85rem;
  margin: -.425rem 0 0 -.425rem;
  border-radius: 50%;
  background: currentColor;
  left: 50%;
  top: 50%;
  transition: left 140ms ease-out, top 140ms ease-out;
}
@media (prefers-reduced-motion: reduce) {
  #pupil, #activity { transition: none; }
}
"""

SCRIPT = """
const activity = document.getElementById("activity");
const emotion  = document.getElementById("emotion");
const pupil    = document.getElementById("pupil");
const fields   = {
  expression: document.getElementById("expression"),
  attention: document.getElementById("attention"),
  yaw: document.getElementById("yaw"),
  pitch: document.getElementById("pitch"),
  revision: document.getElementById("revision"),
  link: document.getElementById("link"),
};

// What the named attention means, for a person reading the page. A renderer
// uses the word; this is the only place it is turned into English, and it is
// deliberately not in the controller - "looking at you" is a caption, not a
// pose.
const LOOKING = {
  ahead: "straight ahead",
  user: "at you",
  screen: "at what it is working on",
  self: "inward, at its own business",
  away: "away",
};

// Half a turn maps to the edge of the box. Gaze is radians and small in
// practice, so this is generous on purpose: it should be obvious that the dot
// moved, not accurate that it moved a specific amount.
const SPAN = Math.PI / 2;
const pct = (radians) => 50 + Math.max(-1, Math.min(1, radians / SPAN)) * 45;

function draw(state) {
  activity.textContent = state.activity;
  activity.dataset.a = state.activity;
  delete activity.dataset.dead;
  // Two lines because they are two facts. An emotion that stays `happy`
  // while the expression moves from `happy` to `lookUp` is the whole reason
  // the controller exists, and one merged line would hide it.
  emotion.textContent = "feeling " + state.emotion;
  fields.expression.textContent = state.expression;
  fields.attention.textContent = LOOKING[state.attention] || state.attention;
  fields.yaw.textContent = state.gaze.yaw.toFixed(3);
  fields.pitch.textContent = state.gaze.pitch.toFixed(3);
  fields.revision.textContent = state.revision;
  pupil.style.left = pct(state.gaze.yaw) + "%";
  // Screen coordinates run the other way from pitch, which is down-negative.
  pupil.style.top = pct(-state.gaze.pitch) + "%";
}

// EventSource reconnects on its own, which is most of why the stream is SSE
// and not a WebSocket. The one thing it will not do is tell you it is trying,
// so the link field says so - a page that silently shows a stale pose is the
// failure this whole module exists to prevent.
const source = new EventSource("/device/stream");
source.addEventListener("state", (event) => {
  fields.link.textContent = "live";
  draw(JSON.parse(event.data));
});
source.addEventListener("open", () => { fields.link.textContent = "live"; });
source.addEventListener("error", () => {
  fields.link.textContent = "reconnecting";
  activity.dataset.dead = "yes";
});
"""


def render() -> str:
    """The whole page. No state is baked in - the stream supplies all of it.

    Serving `idle` here and then correcting it a moment later would be a lie
    with a very short life, and the stream's first frame is the current state
    precisely so that nothing has to guess.
    """
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape("Kai — device")}</title>
<style>{STYLE}</style>
</head>
<body>
<main>
  <h1>device state</h1>
  <p id="activity" data-a="idle">&mdash;</p>
  <p id="emotion">connecting</p>

  <div id="gazebox"><div id="pupil"></div></div>

  <div class="field"><span>expression</span><span id="expression">&mdash;</span></div>
  <div class="field"><span>looking</span><span id="attention">&mdash;</span></div>
  <div class="field"><span>yaw</span><span id="yaw">0.000</span></div>
  <div class="field"><span>pitch</span><span id="pitch">0.000</span></div>
  <div class="field"><span>revision</span><span id="revision">0</span></div>
  <div class="field"><span>stream</span><span id="link">connecting</span></div>
</main>
<script>{SCRIPT}</script>
</body>
</html>
"""
