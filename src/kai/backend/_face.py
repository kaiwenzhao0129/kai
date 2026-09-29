"""Kai's face, and the page that is only the face.

`specs/phase-5.md` step 6 asks for the companion's behaviour before its
geometry: a placeholder renderer proving

    Kai's internal state -> companion intent -> pose -> something drawn

before anyone opens Blender. This is that renderer, in 2D SVG, meant to be
replaced. What is not meant to be replaced is the seam it proves.

## Three constants, because there must be one face

`FACE_CSS`, `FACE_SVG` and `FACE_JS` are exported so `home_page.py` can put the
same face in the unified surface. Two copies would drift, and a companion whose
two renderings disagree is the "box of parts" failure `device.py` exists to
prevent - one state, one face, however many pages show it.

The face draws itself and decides nothing else. A page that wants to do more
with a frame sets `window.onKaiState`, which is how `/companion` renders its
readout and `/` drives its ambient glow.

## It draws a pose and decides nothing

Every value came off the bus: `emotion`, `expression`, `gaze`, `activity` -
exactly what `companion.Pose.as_dict` publishes. `lookUp` raises the pupils
here; *that Kai is thinking* was decided by the controller, and this page is
never told why.

## Nine states, and where they come from

Four are activities and five are feelings. `confused` and `excited` were added
to `device.EMOTIONS` on 2026-09-17 after measuring that the model uses them
correctly, and they are the only faces here with no VRM preset behind them -
which is why `confused` is the only asymmetric one. A single raised brow is what
separates puzzled from unhappy, and no blendshape says it.

**sleeping** is not an emotion. It is drawn when the *stream* stops, the one
state the renderer legitimately owns, because only a client knows its connection
died. Knowing it needed a server change: `EventSource` hides SSE comments from
JavaScript, so the comment heartbeat proved a client alive and left a dead
server undetectable. It is a named event now and liveness is a deadline.
"""

from __future__ import annotations

from typing import Final

FACE_CSS: Final[str] = """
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
}"""
"""How the face moves. Shared, so there is exactly one of it."""

FACE_SVG: Final[str] = """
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
  </svg>"""
"""The face itself. Expects `FACE_CSS` above it and `FACE_JS` below."""

FACE_JS: Final[str] = """
// Emotion -> what the face does with it. The only table here, and it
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
  annoyed:   { brow: -10, lift: 1,  mouth: "M142 199 Q160 196 178 199", squint: 0.8  },
  concerned: { brow: 9,   lift: 2,  mouth: "M140 199 Q160 194 180 199", squint: 1.02 },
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

  // Whatever else this page wants to do with a frame. The face draws
  // itself; a readout, an ambient glow or a status line is the page's
  // business, and keeping that out of here is why one face can serve two.
  if (window.onKaiState) window.onKaiState(state);

  const gy = (state.gaze?.yaw ?? 0).toFixed(2);
  const gp = (state.gaze?.pitch ?? 0).toFixed(2);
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
  // Both are optional. This face is shared, and a page that shows liveness as a
  // word is one design; showing it as a dimmed room is another. Assuming either
  // element exists is how the unified surface silently stopped updating: the
  // throw happened before the state hook ran, so the face lived and the page
  // around it did not.
  const label = el("live");
  if (label) label.textContent = yes ? "awake" : why;
  if (window.onKaiLive) window.onKaiLive(yes, why);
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
listen();"""
"""Draws a pose and calls `window.onKaiState` with the frame, if a page set one."""
