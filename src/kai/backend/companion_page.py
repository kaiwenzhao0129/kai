"""The face. What `device_page.py` deliberately is not.

`specs/phase-5.md` step 6 asks for the companion's *behaviour* before its
geometry: a placeholder renderer that proves the chain

    Kai's internal state -> companion intent -> pose -> something drawn

before anyone opens Blender. This is that renderer. It is 2D, it is a few
hundred lines of SVG, and it is meant to be replaced - what is not meant to be
replaced is the seam it proves.

## It draws a pose and decides nothing

Every value on the page came off the bus: `emotion`, `expression`, `gaze` and
`activity`, exactly the fields `companion.Pose.as_dict` publishes. The renderer
adds no opinion about what a mood means, because the moment it does there are
two places that decide how Kai looks and they drift. `lookUp` raises the pupils
here; *that Kai is thinking* was decided by the controller, and this page is not
told why.

So the interesting test of this file is not whether the face is pretty. It is
that `Controller.expression` could change tomorrow, or a VRM model could replace
the SVG, and neither end would need to know.

## Nine states were asked for; six emotions exist

The plan lists idle, happy, sad, thinking, confused, excited, sleeping,
listening and speaking. Four of those are activities and four are emotions the
device vocabulary already has. Two are not:

- **confused** and **excited** were added on 2026-09-17, after the measurement
  that file's method demanded: given only the six presets the model answered
  three contradiction cases with `<surprised>` and reached for `<excited>`
  when that marker was not even offered; given both, it scored 7/7. They are
  the only faces here with no VRM preset behind them, which is why `confused`
  is also the only asymmetric one - a single raised brow is what separates
  puzzled from unhappy, and no blendshape preset says it.
- **sleeping** is not an emotion at all. It is drawn when the *stream* is gone,
  which is the one state the renderer legitimately owns: only the client knows
  the connection died.

  And knowing it turned out to need a change on the server. `EventSource` hides
  SSE comments from JavaScript, so the comment heartbeat detected a dead client
  and left a dead server undetectable - measured here by killing the backend and
  watching this page keep smiling. The heartbeat is a named event as of
  2026-09-17, and liveness is a deadline rather than an `onerror`.

## Why f-strings are not used here

`device_page.py` renders with f-strings because it interpolates state. This page
interpolates nothing - the first SSE frame carries everything - so it is a plain
constant, and CSS braces stay CSS braces.
"""

from __future__ import annotations

from typing import Final

PAGE: Final[str] = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Kai</title>
<style>
:root {
  color-scheme: light dark;
  --bg: #fbfaf7;
  --ink: #1e1c1a;
  --muted: #6d675f;
  --faint: #948d83;
  --rule: #e2ddd4;
  --skin: #f3ece0;
  --skin-edge: #ddd2c0;
  --eye: #1e1c1a;
  --sclera: #ffffff;
  --glow: #2c6ea8;
  --ok: #2f7d63;
  --warn: #b5761f;
  --dead: #a8402f;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #14130f;
    --ink: #ece7dd;
    --muted: #9a938a;
    --faint: #7b746b;
    --rule: #2b2924;
    --skin: #2a2721;
    --skin-edge: #3c3830;
    --eye: #f4efe6;
    --sclera: #16150f;
    --glow: #6fa8d8;
    --ok: #66b394;
    --warn: #d8a052;
    --dead: #d8776a;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0; min-height: 100vh; background: var(--bg); color: var(--ink);
  font: 14px/1.5 "IBM Plex Sans", system-ui, sans-serif;
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  gap: 1.5rem; padding: 2rem 1rem;
}
#stage { width: min(78vw, 340px); }
svg { width: 100%; height: auto; display: block; }

/* The body breathes. Everything else is driven from the bus. */
#kai { animation: breathe 5.5s ease-in-out infinite; transform-origin: 160px 220px; }
@keyframes breathe {
  0%, 100% { transform: translateY(0) scale(1); }
  50%      { transform: translateY(-4px) scale(1.006); }
}
body[data-activity="thinking"] #kai { animation-duration: 3.4s; }
body[data-activity="speaking"] #kai { animation-duration: 2.6s; }
body[data-live="no"]          #kai { animation-duration: 9s; }

#head, #brow-l, #brow-r, #mouth, #lid-l, #lid-r, #pupils, #ring {
  transition: transform .34s cubic-bezier(.2,.7,.3,1),
              opacity .34s ease, d .34s ease, fill .5s ease;
}

/* Listening: the ring pulses, because a companion that cannot show it is
   listening is a microphone with a face. */
#ring { opacity: 0; }
body[data-activity="listening"] #ring {
  opacity: 1; animation: pulse 1.6s ease-out infinite;
}
/* Scales outward from just clear of the head - 112px against a head half-width
   of 102 - so the ring is never hidden behind the face it belongs to. */
@keyframes pulse {
  0%   { transform: scale(.94); opacity: .6; }
  70%  { transform: scale(1.2); opacity: 0; }
  100% { transform: scale(1.2); opacity: 0; }
}

/* Thinking: three dots, in sequence. */
#dots { opacity: 0; }
body[data-activity="thinking"] #dots { opacity: 1; }
#dots circle { animation: blink-dot 1.25s ease-in-out infinite; }
#dots circle:nth-child(2) { animation-delay: .18s; }
#dots circle:nth-child(3) { animation-delay: .36s; }
@keyframes blink-dot { 0%,100% { opacity: .18; } 50% { opacity: 1; } }

/* Speaking: the mouth moves. Nothing else does, because a talking head that
   nods along reads as a puppet. */
body[data-activity="speaking"] #mouth {
  animation: talk .28s ease-in-out infinite alternate;
}
@keyframes talk { from { transform: scaleY(.6); } to { transform: scaleY(1.35); } }
#mouth { transform-origin: 160px 196px; }

/* Blinking, on the natural side of random: often enough to look alive, rarely
   enough not to look nervous. */
#lid-l, #lid-r { transform-origin: center; transform: scaleY(0); }
body[data-blink="yes"] #lid-l, body[data-blink="yes"] #lid-r { transform: scaleY(1); }

/* Asleep. The only state this page owns: the stream is gone, and only the
   client can know that. */
body[data-live="no"] #kai { filter: grayscale(.75) opacity(.62); }
body[data-live="no"] #lid-l, body[data-live="no"] #lid-r { transform: scaleY(1); }
body[data-live="no"] #zzz { opacity: 1; }
#zzz { opacity: 0; transition: opacity .6s ease; }
#zzz text { animation: drift 3.4s ease-in-out infinite; }
#zzz text:nth-child(2) { animation-delay: .7s; }
#zzz text:nth-child(3) { animation-delay: 1.4s; }
@keyframes drift {
  0%   { opacity: 0; transform: translate(0, 4px); }
  35%  { opacity: .8; }
  100% { opacity: 0; transform: translate(10px, -16px); }
}

#readout {
  display: grid; grid-template-columns: auto auto; gap: .15rem 1.1rem;
  font-family: "IBM Plex Mono", ui-monospace, monospace; font-size: .78rem;
  color: var(--muted); border-top: 1px solid var(--rule); padding-top: .9rem;
  min-width: min(78vw, 340px);
}
#readout dt { color: var(--faint); }
#readout dd { margin: 0; color: var(--ink); }
#link { color: var(--faint); font-size: .75rem; text-decoration: none; }
#link:hover { color: var(--ink); }
#state-dot { color: var(--ok); }
body[data-live="no"] #state-dot { color: var(--dead); }

@media (prefers-reduced-motion: reduce) {
  #kai, #ring, #dots circle, #mouth, #zzz text { animation: none !important; }
}
</style>
</head>
<body data-activity="idle" data-emotion="neutral" data-live="no" data-blink="no">

<div id="stage">
  <svg viewBox="0 0 320 300" role="img" aria-labelledby="alt">
    <title id="alt">Kai</title>

    <!-- listening ring, behind the head -->
    <circle id="ring" cx="160" cy="150" r="112" fill="none"
            stroke="var(--glow)" stroke-width="3" style="transform-origin:160px 150px"/>

    <g id="kai">
      <!-- shoulders: enough body that the head is not floating -->
      <path d="M78 300 Q80 236 160 232 Q240 236 242 300 Z" fill="var(--skin)"
            stroke="var(--skin-edge)" stroke-width="2.5"/>

      <!-- head -->
      <rect id="head" x="58" y="58" width="204" height="168" rx="62"
            fill="var(--skin)" stroke="var(--skin-edge)" stroke-width="2.5"/>

      <!-- antenna -->
      <line x1="160" y1="58" x2="160" y2="34"
            stroke="var(--skin-edge)" stroke-width="3"/>
      <circle id="bulb" cx="160" cy="28" r="7" fill="var(--glow)"/>

      <!-- brows -->
      <rect id="brow-l" x="98"  y="112" width="44" height="7" rx="3.5" fill="var(--eye)"
            style="transform-origin:120px 115px"/>
      <rect id="brow-r" x="178" y="112" width="44" height="7" rx="3.5" fill="var(--eye)"
            style="transform-origin:200px 115px"/>

      <!-- eyes -->
      <g id="eyes">
        <ellipse cx="120" cy="150" rx="26" ry="27" fill="var(--sclera)"
                 stroke="var(--skin-edge)" stroke-width="2"/>
        <ellipse cx="200" cy="150" rx="26" ry="27" fill="var(--sclera)"
                 stroke="var(--skin-edge)" stroke-width="2"/>
        <g id="pupils">
          <circle cx="120" cy="150" r="12" fill="var(--eye)"/>
          <circle cx="200" cy="150" r="12" fill="var(--eye)"/>
        </g>
        <!-- lids, scaled from 0 to 1 to blink -->
        <ellipse id="lid-l" cx="120" cy="150" rx="27" ry="28" fill="var(--skin)"/>
        <ellipse id="lid-r" cx="200" cy="150" rx="27" ry="28" fill="var(--skin)"/>
      </g>

      <!-- mouth -->
      <path id="mouth" d="M138 196 Q160 200 182 196" fill="none"
            stroke="var(--eye)" stroke-width="6" stroke-linecap="round"/>
    </g>

    <!-- thinking dots -->
    <g id="dots" fill="var(--warn)">
      <circle cx="252" cy="74" r="5"/>
      <circle cx="270" cy="66" r="5"/>
      <circle cx="288" cy="58" r="5"/>
    </g>

    <!-- asleep -->
    <g id="zzz" fill="var(--muted)" font-size="18"
       font-family="IBM Plex Mono, monospace">
      <text x="250" y="86">z</text>
      <text x="264" y="70">z</text>
      <text x="278" y="54">z</text>
    </g>
  </svg>
</div>

<dl id="readout">
  <dt>state</dt>
  <dd><span id="state-dot">&#9679;</span> <span id="live">connecting</span></dd>
  <dt>activity</dt><dd id="r-activity">-</dd>
  <dt>emotion</dt><dd id="r-emotion">-</dd>
  <dt>expression</dt><dd id="r-expression">-</dd>
  <dt>gaze</dt><dd id="r-gaze">-</dd>
  <dt>revision</dt><dd id="r-revision">-</dd>
</dl>
<a id="link" href="/device/view">the same bus, without a face &rarr;</a>

<script>
// Emotion -> what the face does with it. The only table on this page, and it
// maps the bus vocabulary onto shapes. It decides nothing about *when*.
const FACES = {
  neutral:   { brow: 0,   lift: 0,  mouth: "M138 196 Q160 200 182 196", squint: 1    },
  happy:     { brow: -6,  lift: -4, mouth: "M136 192 Q160 212 184 192", squint: 0.78 },
  sad:       { brow: 13,  lift: 4,  mouth: "M138 202 Q160 188 182 202", squint: 1    },
  angry:     { brow: -17, lift: 3,  mouth: "M140 200 L180 200",         squint: 0.7  },
  relaxed:   { brow: -3,  lift: -1, mouth: "M140 195 Q160 205 180 195", squint: 0.62 },
  surprised: { brow: 0,   lift: -9, mouth: "M150 196 Q160 214 170 196", squint: 1.18 },
  // Two that VRM has no preset for, so the SVG draws what the preset cannot.
  // One brow up is what makes a face read as puzzled rather than merely
  // unhappy, and it is the only asymmetric face here - hence browR.
  confused:  { brow: -3,  lift: -2, mouth: "M140 199 Q150 193 160 199 Q170 205 180 198",
               squint: 0.92, browR: 11 },
  excited:   { brow: -9,  lift: -7, mouth: "M134 190 Q160 218 186 190", squint: 1.12 },
};

// Expression is the controller's word, not ours. `lookUp` is the only preset it
// emits today beyond the feeling itself; anything unknown is simply ignored,
// which is the right failure for a renderer that must not guess.
const GAZE_NUDGE = { lookUp: { yaw: 0, pitch: 0.34 } };

const body = document.body;
const el = (id) => document.getElementById(id);

function draw(state) {
  const face = FACES[state.emotion] || FACES.neutral;
  body.dataset.activity = state.activity || "idle";
  body.dataset.emotion = state.emotion || "neutral";

  // Brows mirror unless a face says otherwise; `confused` is the one that does.
  const browR = face.browR ?? -face.brow;
  el("brow-l").style.transform = `rotate(${face.brow}deg) translateY(${face.lift}px)`;
  el("brow-r").style.transform = `rotate(${browR}deg) translateY(${face.lift}px)`;
  el("mouth").setAttribute("d", face.mouth);
  el("eyes").style.transform = `scaleY(${face.squint})`;
  el("eyes").style.transformOrigin = "160px 150px";

  // Gaze arrives in radians, left-negative and down-negative (companion/models.py).
  const nudge = GAZE_NUDGE[state.expression] || { yaw: 0, pitch: 0 };
  const yaw = (state.gaze?.yaw ?? 0) + nudge.yaw;
  const pitch = (state.gaze?.pitch ?? 0) + nudge.pitch;
  // 14px of travel per radian keeps a 0.55 rad glance inside the sclera.
  const px = (yaw * 26).toFixed(2), py = (-pitch * 26).toFixed(2);
  el("pupils").style.transform = `translate(${px}px, ${py}px)`;

  const lit = state.activity === "idle" ? "var(--faint)" : "var(--glow)";
  el("bulb").setAttribute("fill", lit);

  el("r-activity").textContent = state.activity ?? "-";
  el("r-emotion").textContent = state.emotion ?? "-";
  el("r-expression").textContent = state.expression ?? "-";
  const gy = (state.gaze?.yaw ?? 0).toFixed(2);
  const gp = (state.gaze?.pitch ?? 0).toFixed(2);
  el("r-gaze").textContent = `${gy}, ${gp}`;
  el("r-revision").textContent = state.revision ?? "-";
}

// Blinking is the renderer's business: nothing on the bus knows about eyelids.
(function blinking() {
  const again = () => setTimeout(blinking, 2600 + Math.random() * 4800);
  if (body.dataset.live !== "yes") return again();
  body.dataset.blink = "yes";
  setTimeout(() => { body.dataset.blink = "no"; again(); }, 130);
})();

// One stream, reconnecting with backoff. A face that goes blank on a dropped
// connection is worse than one that falls asleep: blank looks broken, asleep
// looks like a machine that is off - which is the truth.
//
// `onerror` alone is not enough, and this was measured rather than assumed. Kill
// the backend behind a proxy that holds the socket open and the browser reports
// no error at all: the stream is open, silent, and the face stayed awake for a
// server that had stopped existing. So liveness is a deadline, not an event.
const HEARTBEAT_MS = 15000;   // routes/device.py HEARTBEAT_SECONDS
const SILENCE_MS = 38000;     // two missed heartbeats, plus slack

let wait = 1000;
let lastHeard = Date.now();

function alive(yes, why) {
  body.dataset.live = yes ? "yes" : "no";
  el("live").textContent = yes ? "awake" : why;
}

setInterval(() => {
  const quiet = Date.now() - lastHeard;
  if (quiet > SILENCE_MS) {
    alive(false, "asleep - silent " + Math.round(quiet / 1000) + "s");
  }
}, HEARTBEAT_MS / 3);

function listen() {
  const stream = new EventSource("/device/stream");
  const heard = () => { lastHeard = Date.now(); wait = 1000; alive(true); };

  // Both count as a pulse. A heartbeat proves the server is there without
  // claiming anything changed, which is the whole reason it is a named event.
  stream.addEventListener("heartbeat", heard);

  stream.addEventListener("state", (event) => {
    heard();
    try { draw(JSON.parse(event.data)); } catch (err) { console.error(err); }
  });

  stream.onerror = () => {
    stream.close();
    alive(false, "asleep - no stream");
    setTimeout(listen, wait);
    wait = Math.min(wait * 2, 30000);
  };
}
listen();
</script>
</body>
</html>
"""


def render() -> str:
    """The page. Constant, because the first SSE frame carries the state."""
    return PAGE
