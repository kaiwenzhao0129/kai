"""One Kai, at `/`.

Until now there were three links - `/chat` to talk, `/companion` to see, and
`/console` to find out what was waiting - and `specs/phase-5.md` §22 asks for the
opposite: *the companion should be treated as an integrated part of Kai rather
than a separate application.* Three URLs is three applications.

So this composes them. The same face, from `_face.py`. The same stream. The same
conversation endpoints. Nothing here is a second implementation of anything, and
the pages it composes still work on their own.

## What the design is trying to do, and what it took from elsewhere

The research worth heeding was a caution: *AI chat is the loudest pattern of 2026
and the most over-applied.* A companion that is a chat log with a mascot beside
it is a chat app. So **the face leads**: it is the largest thing, it is on the
left where reading starts, and the conversation is its column rather than the
page's subject.

The rest follows the ambient-dashboard language - translucent surfaces, soft
gradients, rounded cards, status as small quiet tiles rather than a grid of
gauges. One deliberate addition: **the whole page is lit by Kai's mood.** The
glow behind the face and the tint of every surface come from `--mood`, which is
set from the same `emotion` the face draws. When Kai is confused the room is
faintly violet; when it is excited the room warms. That costs nothing - the state
was already on the bus - and it is the difference between an avatar in a page and
a page that belongs to somebody.

## Tools, and the box that went missing

`/chat` has always had a "let Kai use tools" checkbox. This page replaced it as
the front door and did not carry it, so every tool in the registry was
unreachable from the surface people actually use - nine of them on a host with
vision off, ten with it, including `read_own_condition`, whose entire purpose is
answering *"have you noticed anything wrong with yourself?"*. A tool that is
registered and unreachable is the exact failure this project keeps finding, and
it was introduced by the page that was supposed to be one Kai rather than three.

So the box is here, on the same terms: **unticked by default**, because tool
schemas cost about 415 tokens on every turn of the loop, and **disabled when
the host has tools off**, which `/status` already reports. The page stays a
constant - nothing is rendered into it - and a write tool still needs the
confirmation token that the cookie does not carry.

## One sign-in

There is no token box. `auth.py` now lets the cookie reach `POST /chat/stream`
and `POST /memory/conversations`, which is what a person needs to talk and be
remembered, and nothing else - approving a write and running a write tool both
still demand the token itself. The box this removes is the one that caused #107.

## Her voice

Since 2026-09-27 Kai answers aloud. The page splits the streaming reply into
sentences, asks `POST /speech/say` for each (Piper, on Venus's CPU), and plays
them in order through a WebAudio analyser whose output drives the avatar's
mouth - loudness for how open, spectral centroid for which vowel. A "Kai speaks
aloud" box turns it off per browser, and appears only when `/status` reports a
voice. With it off, or on a host with no voice, the mouth falls back to the
procedural movement it had before.
"""

from __future__ import annotations

from typing import Final

_STYLE: Final[str] = """
:root {
  color-scheme: light dark;
  --bg: #f7f5f0; --panel: rgba(255,255,255,.62); --edge: rgba(30,28,26,.10);
  --ink: #1e1c1a; --muted: #6b655c; --faint: #97907f;
  --skin: #f3ece0; --skin-edge: #ddd2c0; --eye: #1e1c1a; --sclera: #fff;
  --glow: #2c6ea8; --ok: #2f7d63; --warn: #b5761f; --dead: #a8402f;
  --mood: 210 38% 52%;
  --bubble-you: rgba(44,110,168,.12);
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #100f0c; --panel: rgba(38,36,31,.55); --edge: rgba(236,231,221,.09);
    --ink: #ece7dd; --muted: #a49c90; --faint: #7b746b;
    --skin: #2a2721; --skin-edge: #3c3830; --eye: #f4efe6; --sclera: #16150f;
    --glow: #6fa8d8; --ok: #66b394; --warn: #d8a052; --dead: #d8776a;
    --bubble-you: rgba(111,168,216,.16);
  }
}
* { box-sizing: border-box; }
html, body { height: 100%; }
body {
  margin: 0; background: var(--bg); color: var(--ink);
  font: 15px/1.55 "IBM Plex Sans", system-ui, -apple-system, sans-serif;
  overflow: hidden;
}

/* The room is lit by whatever Kai is feeling. Two soft lights, one warm and
   one from the mood, neither of them a rectangle. */
body::before, body::after {
  content: ""; position: fixed; inset: -20%; z-index: -1; pointer-events: none;
  transition: background 2.4s ease;
}
body::before {
  background:
    radial-gradient(52vw 52vw at 22% 32%,
      hsl(var(--mood) / .30), transparent 62%),
    radial-gradient(44vw 44vw at 82% 78%,
      hsl(var(--mood) / .16), transparent 66%);
}
body::after {
  background: radial-gradient(70vw 50vw at 50% 0%,
    rgba(255,255,255,.35), transparent 70%);
  mix-blend-mode: soft-light;
}

.shell {
  height: 100%; display: grid; grid-template-columns: minmax(0,.86fr) minmax(0,1.14fr);
  gap: 1.15rem; padding: 1.15rem; max-width: 1500px; margin: 0 auto;
}
.glass {
  background: var(--panel); border: 1px solid var(--edge); border-radius: 22px;
  backdrop-filter: blur(22px) saturate(1.25);
  -webkit-backdrop-filter: blur(22px) saturate(1.25);
  box-shadow: 0 18px 50px -28px rgba(0,0,0,.55);
}

/* -- left: the face leads ------------------------------------------------- */
.stage {
  display: flex; flex-direction: column; align-items: center;
  justify-content: center; gap: .3rem; padding: 1.6rem 1.2rem; min-height: 0;
  position: relative; /* the wardrobe panel docks in here, not over the chat */
}
/* The 3D avatar is the face. It renders into a canvas that fills the stage, over
   the mood-lit background. No 2D fallback: this surface is the avatar. */
#stage { position: relative; width: min(96%, 400px); height: min(56vh, 540px);
  transition: width .45s ease; }
#stage.has-board { width: min(100%, 660px); }
#stage.has-scene #avatar3d canvas { border-radius: 20px; }
#avatar3d {
  position: absolute; inset: 0; display: flex;
  align-items: center; justify-content: center; opacity: 0;
  transition: opacity .7s ease;
}
#avatar3d.ready { opacity: 1; }
#avatar3d canvas { width: 100% !important; height: 100% !important; display: block; }
#avatar3d .avatar-note {
  color: var(--faint); font-size: .82rem; text-align: center; padding: 0 1rem;
  font-family: "IBM Plex Serif", Georgia, serif; font-style: italic;
}
.name {
  font-family: "IBM Plex Serif", Georgia, serif; font-size: 1.45rem;
  letter-spacing: -.01em; margin-top: .6rem;
}
.mood {
  font-family: "IBM Plex Mono", ui-monospace, monospace; font-size: .72rem;
  text-transform: uppercase; letter-spacing: .18em; color: hsl(var(--mood));
  transition: color 1.2s ease;
}
.tiles {
  display: flex; flex-wrap: wrap; gap: .4rem; justify-content: center;
  margin-top: 1.1rem;
}
.tile {
  display: flex; align-items: baseline; gap: .42rem; padding: .34rem .7rem;
  border-radius: 999px; border: 1px solid var(--edge);
  background: rgba(127,127,127,.07);
  font-family: "IBM Plex Mono", monospace; font-size: .71rem; color: var(--muted);
}
.tile b { color: var(--ink); font-weight: 500; }
.tile.warn b { color: var(--warn); }
.tile.bad  b { color: var(--dead); }
.links { margin-top: 1rem; display: flex; gap: 1rem; font-size: .76rem; }
.links a { color: var(--faint); text-decoration: none; }
.links a:hover { color: var(--ink); }

/* -- right: the conversation ---------------------------------------------- */
.talk { display: flex; flex-direction: column; min-height: 0; padding: .5rem; }
#log {
  flex: 1; overflow-y: auto; padding: 1.1rem 1.2rem; display: flex;
  flex-direction: column; gap: .8rem; scroll-behavior: smooth;
}
#log::-webkit-scrollbar { width: 8px; }
#log::-webkit-scrollbar-thumb {
  background: var(--edge); border-radius: 99px;
}
.msg { max-width: 82%; padding: .62rem .9rem; border-radius: 16px;
  white-space: pre-wrap; overflow-wrap: anywhere; }
.msg.you {
  align-self: flex-end; background: var(--bubble-you);
  border: 1px solid var(--edge); border-bottom-right-radius: 5px;
}
.msg.kai {
  align-self: flex-start; background: rgba(127,127,127,.09);
  border: 1px solid var(--edge); border-bottom-left-radius: 5px;
}
.msg.divider { align-self: center; background: none; border: 0; box-shadow: none;
  color: var(--muted); font-size: .8rem; padding: .2rem .6rem; }
.msg.err { align-self: center; color: var(--dead); font-size: .82rem;
  background: none; border: none; }
.empty {
  margin: auto; text-align: center; color: var(--faint); font-size: .86rem;
  font-family: "IBM Plex Serif", Georgia, serif; font-style: italic;
}
.dots span {
  display: inline-block; width: 6px; height: 6px; margin-right: 3px;
  border-radius: 50%; background: currentColor; opacity: .25;
  animation: think 1.2s ease-in-out infinite;
}
.dots span:nth-child(2) { animation-delay: .16s; }
.dots span:nth-child(3) { animation-delay: .32s; }
@keyframes think { 0%,100% { opacity: .22; } 50% { opacity: .9; } }

.compose { display: flex; gap: .55rem; padding: .7rem .8rem; align-items: flex-end;
  border-top: 1px solid var(--edge); }
#say {
  flex: 1; resize: none; max-height: 8.5rem; padding: .62rem .85rem;
  border-radius: 14px; border: 1px solid var(--edge);
  background: rgba(127,127,127,.07); color: var(--ink);
  font: inherit; line-height: 1.45;
}
#say:focus { outline: 2px solid hsl(var(--mood) / .55); outline-offset: 1px; }
#send {
  border: none; border-radius: 14px; padding: .62rem 1rem; cursor: pointer;
  background: hsl(var(--mood) / .92); color: #fff; font: inherit;
  font-weight: 500; transition: background 1.2s ease, opacity .2s ease;
}
#send:disabled { opacity: .45; cursor: default; }
#mic {
  border: none; border-radius: 14px; padding: .62rem .72rem; cursor: pointer;
  background: rgba(127,127,127,.12); color: var(--ink);
  display: grid; place-items: center; transition: background .2s ease;
}
#mic:hover { background: rgba(127,127,127,.2); }
#mic svg { width: 1.05rem; height: 1.05rem; display: block; }
#mic:disabled { opacity: .45; cursor: default; }
#mic.recording { background: hsl(var(--mood) / .92); color: #fff; }
#mic.recording { animation: micpulse 1.3s ease-in-out infinite; }
@keyframes micpulse {
  0%, 100% { box-shadow: 0 0 0 0 hsl(var(--mood) / .5); }
  50% { box-shadow: 0 0 0 .4rem hsl(var(--mood) / 0); }
}
.lets {
  display: flex; align-items: center; gap: .3rem; padding: 0 .85rem .6rem;
  font-size: .76rem; color: var(--muted);
}
.lets input { accent-color: hsl(var(--mood) / .92); }
.lets input:disabled + span { opacity: .5; }
.lets-row { display: flex; flex-wrap: wrap; }
.lets[hidden] { display: none; }
/* Uncensored stays ticked across reloads; say so, so it is never on unnoticed. */
#adult-row:has(input:checked) {
  background: hsl(345 75% 55% / .14); border-radius: 6px; padding: 0 .4rem;
}
#adult-row:has(input:checked) span { color: hsl(345 65% 45%); font-weight: 600; }

@media (max-width: 860px) {
  body { overflow: auto; }
  .shell { grid-template-columns: 1fr; height: auto; }
  #stage { width: min(70%, 260px); height: 42vh; }
  #stage.has-board { width: 100%; }
  .talk { height: 74vh; }
}
@media (prefers-reduced-motion: reduce) {
  * { animation: none !important; transition: none !important; }
}
"""

_BODY: Final[str] = """
<div class="shell">
  <section class="glass stage">
    <div id="stage">
      <div id="avatar3d" aria-hidden="true"></div>
    </div>
    <div class="name">Kai</div>
    <div class="mood" id="mood">connecting</div>
    <div class="tiles">
      <span class="tile" id="t-nodes">nodes <b>-</b></span>
      <span class="tile" id="t-checks">checks <b>-</b></span>
      <span class="tile" id="t-memories">memories <b>-</b></span>
      <span class="tile" id="t-model">model <b>-</b></span>
    </div>
    <div class="links">
      <a href="/console">console</a>
      <a href="/diary">diary</a>
      <a href="#" id="framing">full body</a>
      <a href="/avatar/">full screen</a>
    </div>
  </section>

  <section class="glass talk">
    <div id="log"><p class="empty">Say something to Kai.</p></div>
    <form class="compose" id="compose">
      <textarea id="say" rows="1" placeholder="Talk to Kai&#8230;"
                autocomplete="off"></textarea>
      <button id="mic" type="button" title="Talk to Kai"
              aria-label="Record a voice message">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
             stroke-width="2" stroke-linecap="round" stroke-linejoin="round"
             aria-hidden="true">
          <path d="M12 2a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z"/>
          <path d="M19 10a7 7 0 0 1-14 0"/>
          <line x1="12" y1="17" x2="12" y2="21"/></svg>
      </button>
      <button id="send" type="submit">Send</button>
    </form>
    <div class="lets-row">
      <label class="lets">
        <input type="checkbox" id="tools" disabled>
        <span id="tools-note">Let Kai use tools</span>
      </label>
      <label class="lets" id="adult-row" hidden>
        <input type="checkbox" id="adult">
        <span>Uncensored</span>
      </label>
      <label class="lets" id="speak-row" hidden>
        <input type="checkbox" id="speak" checked>
        <span>Kai speaks aloud</span>
      </label>
    </div>
  </section>
</div>
"""

_JS: Final[str] = """
// -- the room takes its colour from the mood ------------------------------
const MOOD_HUE = {
  neutral:   "210 26% 54%",
  happy:     "41 72% 55%",
  excited:   "18 82% 60%",
  relaxed:   "165 40% 46%",
  sad:       "216 44% 56%",
  angry:     "6 62% 56%",
  annoyed:   "14 48% 52%",
  concerned: "250 30% 58%",
  surprised: "280 46% 62%",
  confused:  "265 32% 58%",
};

// The face draws itself; this is everything else the frame is good for.
window.onKaiState = (state) => {
  const hue = MOOD_HUE[state.emotion] || MOOD_HUE.neutral;
  document.documentElement.style.setProperty("--mood", hue);
  const mood = document.getElementById("mood");
  mood.textContent = state.activity === "idle"
    ? (state.emotion || "neutral")
    : `${state.emotion || "neutral"} \\u00b7 ${state.activity}`;
};

// A dropped stream dims the room rather than announcing itself: the face
// already falls asleep, and two ways of saying the same thing is one too many.
window.onKaiLive = (yes, why) => {
  if (!yes) document.getElementById("mood").textContent = why || "asleep";
};

// -- the quiet tiles -------------------------------------------------------
function tile(id, value, tone) {
  const el = document.getElementById(id);
  el.querySelector("b").textContent = value;
  el.className = "tile" + (tone ? " " + tone : "");
}

let voiceReady = false;   // does this host have a voice? (`/status`)

async function refreshStatus() {
  try {
    const status = await (await fetch("/status")).json();
    const nodes = `${status.nodes_present}/${status.nodes}`;
    tile("t-nodes", nodes, status.nodes_present < status.nodes ? "warn" : "");
    tile("t-checks", status.checks_failing,
         status.checks_failing > 0 ? "bad" : "");
    tile("t-memories", status.memories);
    tile("t-model", status.brain_model || "-",
         status.brain_available ? "" : "bad");
    // Reported rather than rendered into the page, which is what keeps this
    // page a constant: the host decides whether tools exist at all, and
    // `/status` already answers that.
    const tools = document.getElementById("tools");
    tools.disabled = !status.tools_enabled;
    if (!status.tools_enabled) {
      document.getElementById("tools-note").textContent =
        "Tools are off on this host";
    }
    // Same for her voice: offered only when the host has one, so the box
    // never promises speech that would come back 501.
    voiceReady = !!status.voice_available;
    document.getElementById("speak-row").hidden = !voiceReady;
    // The owner's uncensored mode: offered only where the host names a model
    // for it. The first reply after switching waits while the model loads.
    document.getElementById("adult-row").hidden = !status.adult_available;
  } catch (err) {
    tile("t-model", "unreachable", "bad");
  }
}
refreshStatus();
setInterval(refreshStatus, 30000);

// -- talking ---------------------------------------------------------------
// One conversation per page load, created lazily. Without it the turns are
// never recorded and the day teaches Kai nothing - see specs/phase-5.md step 4.
let conversation = null;
async function conversationId() {
  if (conversation !== null) return conversation;
  const made = await fetch("/memory/conversations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: "{}",
  });
  conversation = (await made.json()).id;
  return conversation;
}

const log = document.getElementById("log");
const say = document.getElementById("say");
const send = document.getElementById("send");

// A persona switch, however it happened: send the next message to the fresh
// conversation it opened, and mark the change in the log. The body follows
// through the avatar (window.KaiPersonas); the greeting arrives as the reply.
function followPersona(swap, before) {
  conversation = swap.conversation_id;
  const line = bubble("kai", "— now talking to " + swap.display_name + " —");
  line.classList.add("divider");
  // Above the reply that is already on screen waiting for its words, so the
  // greeting reads as the new persona's first line rather than the old one's.
  if (before && before.parentNode === log) log.insertBefore(line, before);
  if (window.KaiPersonas) window.KaiPersonas.follow(swap.persona_id);
}

// The name under the face is whoever is speaking.
const nameplate = document.querySelector(".name");
window.addEventListener("kai-persona-shown", (e) => {
  if (nameplate) nameplate.textContent = e.detail.display_name || "Kai";
});

// The canvas (Track B). The stage is a portrait box sized for a face; while
// the board holds something it widens so the notes sit beside her rather than
// over her, and a scene gets rounded corners so it reads as a window.
const stage = document.getElementById("stage");
window.addEventListener("kai-board", (e) => {
  if (!stage) return;
  stage.classList.toggle("has-board", e.detail.count > 0);
  stage.classList.toggle("has-scene", e.detail.scene !== "plain");
});

// A card in the wardrobe: the same, and the greeting spoken here, since no
// reply is streaming to carry it.
window.onKaiPersona = (swap) => {
  followPersona(swap);
  if (swap.greeting) {
    bubble("kai", swap.greeting);
    voice.unlock();
    voice.say(swap.greeting);
  }
};

// Kai speaking first (backend/speakup.py): the device stream's `said` moves,
// and the line is shown, said aloud if her voice is on, and its conversation
// adopted so a reply continues from it. The first frame only sets the mark -
// a line from before this page opened is not replayed.
let saidSeen = null;
window.addEventListener("kai-said", async (e) => {
  const id = e.detail;
  if (saidSeen === null) { saidSeen = id; return; }
  if (!id || id <= saidSeen) return;
  saidSeen = id;
  try {
    const line = await (await fetch("/device/said")).json();
    if (!line.text) return;
    if (line.conversation_id) conversation = line.conversation_id;
    bubble("kai", line.text);
    voice.say(line.text);
  } catch (_) { /* a missed line is not worth an error on the page */ }
});

function bubble(cls, text) {
  const empty = log.querySelector(".empty");
  if (empty) empty.remove();
  const node = document.createElement("div");
  node.className = "msg " + cls;
  node.textContent = text;
  log.appendChild(node);
  log.scrollTop = log.scrollHeight;
  return node;
}

window.addEventListener("kai-speech-interrupt", () => voice.stop({ notify: false }));
window.addEventListener("kai-audio-output", (event) => {
  if (event.detail?.enabled === false) voice.stop({ notify: false });
});
window.addEventListener("kai-audio-input", (event) => {
  const enabled = event.detail?.enabled !== false;
  window.KaiAudioInputEnabled = enabled;
  if (mediaStream) {
    for (const track of mediaStream.getAudioTracks()) track.enabled = enabled;
  }
});
window.addEventListener("kai-proactive-briefing", (event) => {
  const text = event.detail?.text;
  if (typeof text === "string" && text) bubble("kai", "Daily system briefing: " + text);
});

say.addEventListener("input", () => {
  say.style.height = "auto";
  say.style.height = Math.min(say.scrollHeight, 136) + "px";
});

// Enter sends; Shift+Enter is a newline. A companion you have to reach for the
// mouse to answer is a form.
say.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    document.getElementById("compose").requestSubmit();
  }
});


// Voice. `getUserMedia` needs a secure context, which `tailscale serve` gives
// this page on :8443. The clip goes to `/chat/voice`, which transcribes and
// answers in one trip (Module 27): `heard` becomes the person's line, `text`
// Kai's, which she then says aloud through `/speech/say` like any reply.
//
// The first cut of this shipped and never once reached the server: it recorded
// only until a *second* tap, so a person who tapped, spoke and waited for an
// answer - the obvious thing - recorded forever and sent nothing (traced
// 2026-09-25: mic permission granted, zero POST /chat/voice). Two changes fix
// that for good. One, it auto-stops after a breath of silence, so you tap once
// and talk; a second tap still sends immediately, and a hard cap means it can
// never run away. Two, it decodes the recording to 16 kHz mono WAV in the
// browser before sending, so the server never has to guess a container/codec
// (Safari records mp4, Chrome webm/opus) - a WAV whisper always reads, and a
// tenth the bytes over the dorm wifi.
const mic = document.getElementById("mic");
let recorder = null, chunks = [], recording = false, mediaStream = null;
let vadCtx = null, vadRAF = null, hardCap = null, heardSpeech = false;

// Over plain HTTP `navigator.mediaDevices` is undefined; hide the button rather
// than offer one that cannot work.
if (!navigator.mediaDevices || !window.MediaRecorder) {
  mic.style.display = "none";
}

// Record in whatever this browser actually supports; let it choose if none of
// these are offered rather than throwing from the constructor.
function pickMime() {
  const want = ["audio/webm;codecs=opus", "audio/webm",
                "audio/ogg;codecs=opus", "audio/mp4", "audio/aac"];
  const supported = window.MediaRecorder.isTypeSupported;
  for (const t of want) {
    if (supported && supported(t)) return t;
  }
  return "";
}

async function startRecording() {
  if (window.KaiAudioInputEnabled === false) {
    bubble("kai", "Microphone input is muted on Venus.");
    return;
  }
  voice.stop();
  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true },
    });
  } catch (err) {
    bubble("kai", "I can't reach a microphone - allow mic access and try again.");
    return;
  }
  chunks = []; heardSpeech = false;
  const mime = pickMime();
  try {
    recorder = mime ? new MediaRecorder(mediaStream, { mimeType: mime })
                    : new MediaRecorder(mediaStream);
  } catch (err) {
    teardownStream();
    bubble("kai", "This browser can't record audio (" + (err.message || err) + ").");
    return;
  }
  recorder.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
  recorder.onstop = onRecorderStop;
  recorder.start(200);            // flush every 200ms so a short clip is never lost
  recording = true;
  mic.classList.add("recording");
  mic.title = "Stop and send";
  startVAD();                     // auto-stop after a pause
  hardCap = setTimeout(stopRecording, 30000);  // never record forever
}

function teardownStream() {
  if (mediaStream) mediaStream.getTracks().forEach((t) => t.stop());
  mediaStream = null;
  stopVAD();
  clearTimeout(hardCap); hardCap = null;
}

function stopRecording() {
  if (recorder && recording && recorder.state !== "inactive") {
    try { recorder.stop(); } catch (_) { /* already stopping */ }
  }
  recording = false;
  mic.classList.remove("recording");
  mic.title = "Talk to Kai";
  stopVAD();
  clearTimeout(hardCap); hardCap = null;
}

// Voice-activity auto-stop: watch the mic's own level and end the take once we
// have heard speech and then a clear pause. A pure nicety layered over the tap -
// if the AudioContext is blocked or silent, the hard cap and a second tap still
// send - so it never becomes the thing that breaks recording.
function startVAD() {
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    vadCtx = new AC();
    const src = vadCtx.createMediaStreamSource(mediaStream);
    const an = vadCtx.createAnalyser();
    an.fftSize = 1024;
    src.connect(an);
    const buf = new Uint8Array(an.fftSize);
    // Per-kiosk calibration: localStorage key `kai-vad-speak`, clamped so
    // accidental values cannot make speech detection unusable.
    let savedSpeak = NaN;
    try {
      const savedValue = localStorage.getItem("kai-vad-speak");
      if (savedValue !== null && savedValue.trim() !== "") savedSpeak = Number(savedValue);
    } catch (_) { /* private browsing keeps the default threshold */ }
    const SPEAK = Number.isFinite(savedSpeak)
      ? Math.max(0.003, Math.min(0.05, savedSpeak)) : 0.012;
    const SILENCE_MS = 1100, MIN_MS = 400;
    let silentFor = 0, elapsed = 0, last = performance.now();
    const tick = () => {
      if (!recording) return;
      an.getByteTimeDomainData(buf);
      let sum = 0;
      for (let i = 0; i < buf.length; i++) {
        const v = (buf[i] - 128) / 128; sum += v * v;
      }
      const rms = Math.sqrt(sum / buf.length);
      const now = performance.now(), d = now - last; last = now; elapsed += d;
      if (rms > SPEAK) { heardSpeech = true; silentFor = 0; }
      else if (heardSpeech) { silentFor += d; }
      if (heardSpeech && silentFor > SILENCE_MS && elapsed > MIN_MS) {
        stopRecording(); return;
      }
      vadRAF = requestAnimationFrame(tick);
    };
    vadRAF = requestAnimationFrame(tick);
  } catch (_) { /* no VAD; tap-to-send and the hard cap still work */ }
}

function stopVAD() {
  if (vadRAF) cancelAnimationFrame(vadRAF);
  vadRAF = null;
  if (vadCtx) { vadCtx.close().catch(() => {}); vadCtx = null; }
}

async function onRecorderStop() {
  teardownStream();
  const mime = (recorder && recorder.mimeType) || "audio/webm";
  const blob = new Blob(chunks, { type: mime });
  if (!blob.size) return;         // nothing captured - stay silent, do not send
  let payload = blob, type = blob.type || "audio/webm";
  try { payload = await toWav16k(blob); type = "audio/wav"; }
  catch (_) { /* decode failed; send the raw clip and let the server try */ }
  await sendVoice(payload, type);
}

// Decode whatever the recorder produced and re-encode it as 16 kHz mono 16-bit
// PCM WAV - the format faster-whisper reads with no container guesswork.
async function toWav16k(blob) {
  const AC = window.AudioContext || window.webkitAudioContext;
  const ctx = new AC();
  const decoded = await ctx.decodeAudioData(await blob.arrayBuffer());
  ctx.close().catch(() => {});
  const chan = decoded.numberOfChannels, len = decoded.length;
  const mono = new Float32Array(len);
  for (let c = 0; c < chan; c++) {
    const d = decoded.getChannelData(c);
    for (let i = 0; i < len; i++) mono[i] += d[i] / chan;
  }
  const outRate = 16000, inRate = decoded.sampleRate;
  const outLen = Math.round(len * outRate / inRate);
  const out = new Float32Array(outLen);
  for (let i = 0; i < outLen; i++) {           // linear resample, plenty for speech
    const t = i * inRate / outRate;
    const i0 = Math.floor(t), i1 = Math.min(i0 + 1, len - 1), f = t - i0;
    out[i] = mono[i0] * (1 - f) + mono[i1] * f;
  }
  return encodeWav(out, outRate);
}

function encodeWav(samples, rate) {
  const buf = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buf);
  const wr = (o, s) => {
    for (let i = 0; i < s.length; i++) view.setUint8(o + i, s.charCodeAt(i));
  };
  wr(0, "RIFF"); view.setUint32(4, 36 + samples.length * 2, true); wr(8, "WAVE");
  wr(12, "fmt "); view.setUint32(16, 16, true); view.setUint16(20, 1, true);
  view.setUint16(22, 1, true); view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true); view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  wr(36, "data"); view.setUint32(40, samples.length * 2, true);
  let o = 44;
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(o, s < 0 ? s * 0x8000 : s * 0x7fff, true); o += 2;
  }
  return new Blob([view], { type: "audio/wav" });
}

async function sendVoice(blob, type) {
  const heard = bubble("you", "");
  heard.innerHTML =
    '<span class="dots"><span></span><span></span><span></span></span>';
  const answer = bubble("kai", "");
  answer.innerHTML =
    '<span class="dots"><span></span><span></span><span></span></span>';
  send.disabled = true; mic.disabled = true;
  try {
    const ext = type === "audio/wav" ? "wav"
              : type.includes("mp4") ? "mp4"
              : type.includes("ogg") ? "ogg" : "webm";
    const form = new FormData();
    form.append("audio", blob, "voice." + ext);
    form.append("conversation_id", await conversationId());
    form.append("use_tools", document.getElementById("tools").checked);
    const res = await fetch("/chat/voice", { method: "POST", body: form });
    if (res.status === 501) throw new Error("no-speech");
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();
    if (data.persona) followPersona(data.persona, answer);
    heard.textContent = (data.heard && data.heard.text) || "(couldn't make that out)";
    if (data.text) { answer.textContent = data.text; talkFor(data.text); }
    else { answer.remove(); }
  } catch (err) {
    answer.remove();
    heard.textContent = err.message === "no-speech"
      ? "Voice isn't set up on this machine."
      : "Something went wrong with that recording.";
    heard.className = "msg kai";
  } finally {
    send.disabled = false; mic.disabled = false;
  }
}

// The tap is also the gesture that unlocks her voice for the reply, and it
// silences her if she is mid-sentence: you do not wait for Kai to finish.
mic.addEventListener("click", () => {
  voice.unlock();
  voice.stop();
  recording ? stopRecording() : startRecording();
});


// -- her voice ---------------------------------------------------------------
// Kai says her replies aloud through `/speech/say` - Piper or GPT-SoVITS - one
// sentence at a time while the reply is still streaming, so she starts talking
// after the first sentence rather than after the last. Sentences are fetched as
// soon as they are complete and played strictly in order.
//
// Her mouth is driven by that audio, not by a timer: every frame reads the
// sound actually leaving the speaker, and its loudness opens the mouth while its
// spectral centroid picks the vowel shape. Calibrated on Piper's own output
// (2026-09-27, jenny_dioco and kristin): speech runs ~0.06-0.44 RMS and the
// centroid ~400 Hz-2.3 kHz, so the bands below split it into roughly even
// shares instead of one stuck vowel. It cannot drift out of sync - it *is* the
// sound - and a pause in the speech is a closed mouth.
const speakBox = document.getElementById("speak");
const adultBox = document.getElementById("adult");
try { adultBox.checked = localStorage.getItem("kai-adult") === "on"; } catch (_) {}
adultBox.addEventListener("change", () => {
  const on = adultBox.checked ? "on" : "off";
  try { localStorage.setItem("kai-adult", on); } catch (_) {}
});
try { speakBox.checked = localStorage.getItem("kai-speak") !== "off"; } catch (_) {}
function speaking() {
  return voiceReady && speakBox.checked && window.KaiAudioOutputEnabled !== false;
}

const voice = (() => {
  let ctx = null, analyser = null, timeBuf = null, freqBuf = null;
  let generation = 0, chain = Promise.resolve(), source = null, raf = null;
  const requests = new Set();

  // Browsers start audio only from a gesture, so this runs on Send and on the
  // mic tap. Everything after - including a reply that arrives seconds later -
  // then plays through the context that gesture unlocked.
  function unlock() {
    try {
      if (!ctx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        ctx = new AC();
        analyser = ctx.createAnalyser();
        analyser.fftSize = 1024;
        analyser.smoothingTimeConstant = 0.3;
        analyser.connect(ctx.destination);
        timeBuf = new Float32Array(analyser.fftSize);
        freqBuf = new Float32Array(analyser.frequencyBinCount);
      }
      if (ctx.state === "suspended") ctx.resume();
    } catch (_) { ctx = null; }
  }

  function say(text) {
    if (!ctx || !speaking() || !/[\\p{L}\\p{N}]/u.test(text)) return;
    const gen = generation;
    const controller = new AbortController();
    requests.add(controller);
    // Fetched now, in parallel with whatever is playing; played in turn.
    const audio = fetch("/speech/say", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
      signal: controller.signal,
    })
      .then(async (r) => {
        if (!r.ok) return null;
        // Her voice just fell back (the server hands this out once, ever):
        // say why before the sentence that sounds different.
        const notice = r.headers.get("X-Kai-Voice-Notice");
        const bytes = await r.arrayBuffer();
        return { bytes, notice: notice ? fetchVoice(notice) : null };
      })
      .then(async (got) => {
        if (!got || gen !== generation) return null;
        return { main: await ctx.decodeAudioData(got.bytes), notice: got.notice };
      })
      .catch(() => null);
    audio.finally(() => requests.delete(controller));
    chain = chain.then(async () => {
      const got = await audio;
      if (!got || gen !== generation) return;
      const notice = got.notice ? await got.notice : null;
      if (notice && gen === generation) await play(notice);
      if (gen === generation) await play(got.main);
    });
  }

  function fetchVoice(text) {
    return fetch("/speech/say", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    })
      .then((r) => (r.ok ? r.arrayBuffer() : null))
      .then((b) => (b ? ctx.decodeAudioData(b) : null))
      .catch(() => null);
  }

  function play(buffer) {
    return new Promise((resolve) => {
      const src = ctx.createBufferSource();
      src.buffer = buffer;
      src.connect(analyser);
      src.onended = () => {
        if (source === src) { source = null; mouth(null); }
        resolve();
      };
      source = src;
      src.start();
      if (!raf) raf = requestAnimationFrame(frame);
    });
  }

  // Barge-in: a new message or a mic tap silences her at once, and anything
  // still queued or in flight from the old reply is dropped by generation.
  function stop({ notify = true } = {}) {
    generation++;
    chain = Promise.resolve();
    for (const request of requests) request.abort();
    requests.clear();
    if (source) { try { source.stop(); } catch (_) {} }
    mouth(null);
    if (notify) fetch("/speech/cancel", { method: "POST" }).catch(() => {});
  }

  function mouth(shape, level) {
    if (window.updateMouthSync) window.updateMouthSync(shape, level);
  }

  function shape() {
    analyser.getFloatFrequencyData(freqBuf);
    const hz = ctx.sampleRate / analyser.fftSize;
    let sum = 0, weighted = 0;
    for (let i = Math.ceil(150 / hz); i <= Math.floor(4000 / hz); i++) {
      const amp = Math.pow(10, freqBuf[i] / 20);
      sum += amp; weighted += amp * i * hz;
    }
    const c = sum > 0 ? weighted / sum : 0;
    // Soft spectral-centroid memberships cross-fade the five VRM vowel
    // visemes instead of snapping between one preset at a time.
    const centers = { U: 420, O: 700, A: 1120, E: 1780, I: 2450 };
    const widths = { U: 360, O: 430, A: 570, E: 720, I: 900 };
    const weights = {};
    let total = 0;
    for (const [vowel, center] of Object.entries(centers)) {
      const distance = (c - center) / widths[vowel];
      weights[vowel] = Math.exp(-0.5 * distance * distance);
      total += weights[vowel];
    }
    if (total > 0) for (const vowel of Object.keys(weights)) weights[vowel] /= total;
    return weights;
  }

  function frame() {
    raf = null;
    if (!source) return;
    analyser.getFloatTimeDomainData(timeBuf);
    let sum = 0;
    for (let i = 0; i < timeBuf.length; i++) sum += timeBuf[i] * timeBuf[i];
    const rms = Math.sqrt(sum / timeBuf.length);
    const open = Math.min(1, Math.max(0, (rms - 0.03) / 0.3));
    if (open < 0.04) mouth(null);
    else mouth(shape(), 0.2 + open * 0.75);
    raf = requestAnimationFrame(frame);
  }

  return { unlock, say, stop };
})();

speakBox.addEventListener("change", () => {
  const on = speakBox.checked;
  try { localStorage.setItem("kai-speak", on ? "on" : "off"); } catch (_) {}
  if (on) voice.unlock(); else voice.stop();
});

// Streamed text to whole sentences. A sentence ends at . ! ? or an ellipsis
// followed by a space (so "3.5" and "e.g" mid-token do not split early), or at a
// newline. A long run with no full stop breaks at its last comma, so she is not
// silent for a whole paragraph.
function sentences(emit) {
  // Full-width 。！？ end a Japanese or Chinese sentence with no space after
  // them, so they split at once - before this, a Japanese reply was one
  // "sentence" she could only start saying after the last token arrived.
  const WIDE = "。！？";
  const ENDS = ".!?…";
  const CLOSERS = ENDS + WIDE + "\\"')]”’」』";
  // Where the *first* chunk of a reply may end early: at a clause, not only a
  // sentence. Her first word waits for the whole first chunk to be made (~0.7 s
  // per second of speech, on the CPU), so a reply that opened with a long
  // sentence kept her silent while the model was already writing the next one.
  // After the first chunk, sentences again: clause-sized pieces all the way
  // through would make her phrasing choppy for no gain.
  const CLAUSE = ",;—";
  const WIDE_CLAUSE = "、，；";
  let pending = "", first = true;
  // A line of one to three words ("Hello!", "Sure.") waits and is said with
  // the next one. The cloned voice garbled most of its failures on lines that
  // short - "Hello again!" came back as "Haraoge!" - and a longer line gives
  // it the context to get them right, for one less round trip.
  let held = "";
  const words = (s) => s.split(/\\s+/).filter(Boolean).length;
  const cjkText = (s) => /[぀-ヿ㐀-鿿]/u.test(s);
  const isShort = (s) => cjkText(s) ? s.length < 6 : words(s) < 4;
  const take = (n, last) => {
    let s = pending.slice(0, n).trim();
    pending = pending.slice(n);
    const cjk = /^[　-鿿＀-￯]/u.test(s);
    if (held && s) s = held + (cjk ? "" : " ") + s;
    else if (held) s = held;
    held = "";
    if (!s) return;
    if (!last && isShort(s)) { held = s; return; }
    first = false;
    emit(s);
  };
  // Inside an open `code span` nothing breaks early: "f(a, b)" is one thing.
  const inCode = (i) => (pending.slice(0, i).match(/`/g) || []).length % 2 === 1;
  // 0: not a break. -1: cannot tell yet - "1," may still become "1,000".
  // Otherwise where the first chunk ends. A comma or semicolon counts only
  // with a space after it, so numbers and "a,b" never split; a dash needs
  // none. At least four words must come before it, counting a held short line.
  const clause = (i) => {
    if (!first || inCode(i)) return 0;
    const c = pending[i];
    const lead = (held ? held + " " : "") + pending.slice(0, i);
    if (WIDE_CLAUSE.includes(c)) {
      return cjkText(lead) && lead.length >= 8 ? i + 1 : 0;
    }
    if (!CLAUSE.includes(c)) return 0;
    if (words(lead) < 4) return 0;
    if (c === "—") return i + 1;
    if (i + 1 >= pending.length) return -1;
    return " \\t".includes(pending[i + 1]) ? i + 1 : 0;
  };
  return {
    push(text) {
      pending += text;
      for (let i = 0; i < pending.length; i++) {
        if (pending[i] === "\\n") { take(i + 1); i = -1; continue; }
        const cut = clause(i);
        if (cut < 0) break;
        if (cut > 0) { take(cut); i = -1; continue; }
        if (WIDE.includes(pending[i])) {
          let j = i + 1;
          while (j < pending.length && CLOSERS.includes(pending[j])) j++;
          take(j); i = -1; continue;
        }
        if (!ENDS.includes(pending[i])) continue;
        let j = i + 1;
        while (j < pending.length && CLOSERS.includes(pending[j])) j++;
        if (j >= pending.length) break;       // "3." may yet become "3.5"
        if (" \\t".includes(pending[j])) { take(j); i = -1; }
      }
      if (pending.length > 220) {
        const k = pending.lastIndexOf(", ");
        if (k > 40) take(k + 1);
      }
    },
    flush() { take(pending.length, true); },
  };
}

// Procedural mouth movement: the fallback when her voice is off or this host has
// none. Anime talking reads fine without real phonemes. A no-op when the 3D
// avatar is absent (window.updateMouthSync undefined).
let mouthTimer = null, talkStop = null;
const VISEMES = ["A", "I", "U", "E", "O"];
function startTalking() {
  if (!window.updateMouthSync || speaking()) return;
  stopTalking();
  mouthTimer = setInterval(() => {
    window.updateMouthSync(VISEMES[(Math.random() * VISEMES.length) | 0]);
  }, 110);
}
function stopTalking() {
  if (talkStop) { clearTimeout(talkStop); talkStop = null; }
  if (!mouthTimer) return;          // her voice owns the mouth; leave it be
  clearInterval(mouthTimer); mouthTimer = null;
  if (window.updateMouthSync) window.updateMouthSync(null);
}
// For the one-shot voice reply (no token stream to bound it): speak it, or, with
// no voice, talk for a spell scaled to the reply length, then close.
function talkFor(text) {
  if (speaking()) {
    const s = sentences((line) => voice.say(line));
    s.push(text || ""); s.flush();
    return;
  }
  startTalking();
  talkStop = setTimeout(stopTalking, Math.min(7000, 700 + (text || "").length * 45));
}


document.getElementById("compose").addEventListener("submit", async (event) => {
  event.preventDefault();
  const prompt = say.value.trim();
  if (!prompt) return;

  bubble("you", prompt);
  say.value = ""; say.style.height = "auto";
  send.disabled = true;
  voice.unlock();                   // this submit is the gesture audio needs
  voice.stop();                     // and a new message interrupts the old reply
  const spoken = sentences((line) => voice.say(line));

  const answer = bubble("kai", "");
  answer.innerHTML =
    '<span class="dots"><span></span><span></span><span></span></span>';
  let first = true;

  try {
    const response = await fetch("/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt,
        conversation_id: await conversationId(),
        // The box `/chat` has always had, and this page did not - so the
        // surface that replaced it could not reach a single one of Kai's
        // tools, `read_own_condition` included. Unticked by default: tool
        // schemas cost tokens on every turn of the loop.
        use_tools: document.getElementById("tools").checked,
        adult: !document.getElementById("adult-row").hidden
          && document.getElementById("adult").checked,
      }),
    });
    if (!response.ok) throw new Error("HTTP " + response.status);

    // SSE over fetch: frames are separated by a blank line, and a frame is
    // `event:` then `data:`. Kept here rather than using EventSource because
    // EventSource cannot POST.
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split("\\n\\n");
      buffer = frames.pop();
      for (const frame of frames) {
        const kind = (frame.match(/^event: (.*)$/m) || [])[1];
        const body = (frame.match(/^data: (.*)$/m) || [])[1];
        if (kind === "persona" && body) {
          // "Switch to Rin": the reply that follows is her greeting, and
          // the next message belongs to the fresh conversation.
          followPersona(JSON.parse(body), answer);
          continue;
        }
        if (kind !== "token" || !body) continue;
        const token = JSON.parse(body).text || "";
        if (first) { answer.textContent = ""; first = false; startTalking(); }
        answer.textContent += token;
        spoken.push(token);
        log.scrollTop = log.scrollHeight;
      }
    }
    spoken.flush();
    if (first) answer.remove();
  } catch (err) {
    answer.remove();
    bubble("err", "Kai did not answer: " + err.message);
  } finally {
    stopTalking();
    send.disabled = false;
    say.focus();
  }
});
say.focus();
"""

# The 3D avatar is an ES module served from /avatar (Module 35), and it pulls
# Three.js + three-vrm from a CDN via this import map. Pinned to the same versions
# as /avatar/index.html so the two surfaces resolve the identical files.
_THREE_URL = "https://cdn.jsdelivr.net/npm/three@0.169.0/build/three.module.js"
_ADDONS_URL = "https://cdn.jsdelivr.net/npm/three@0.169.0/examples/jsm/"
_VRM_URL = "https://cdn.jsdelivr.net/npm/@pixiv/three-vrm@3.4.0/lib/three-vrm.module.js"
# Only fetched if the owner has put a `.vrma` clip in ~/kai/avatar/clips.
_VRMA_URL = (
    "https://cdn.jsdelivr.net/npm/@pixiv/three-vrm-animation@3.4.0"
    "/lib/three-vrm-animation.module.js"
)
_IMPORTMAP: Final[str] = f"""
<script type="importmap">
{{
  "imports": {{
    "three": "{_THREE_URL}",
    "three/addons/": "{_ADDONS_URL}",
    "@pixiv/three-vrm": "{_VRM_URL}",
    "@pixiv/three-vrm-animation": "{_VRMA_URL}"
  }}
}}
</script>
"""

# The 3D avatar IS the face here - there is no 2D fallback. It boots into the
# left column and takes the same `/device/stream` feed, so it reacts to the real
# Kai; its emotion also lights the room and sets the mood label (the job FACE_JS
# used to do), so this page needs only one feed. A note shows if WebGL is absent
# or the model cannot load, rather than a blank box.
_AVATAR_JS: Final[str] = """
import { boot } from "/avatar/kai-avatar.js";

const host = document.getElementById("avatar3d");
const note = (text) => {
  host.innerHTML = '<p class="avatar-note">' + text + "</p>";
  host.classList.add("ready");
};

if (!window.WebGLRenderingContext) {
  note("This device can't show the 3D avatar (no WebGL).");
} else {
  // Waist up by default on this page; "full body" in the links shows her head
  // to toe, and the choice is remembered. `?framing=` still wins.
  let framing = "waist";
  try { framing = localStorage.getItem("kai.framing") || "waist"; } catch {}
  const asked = new URLSearchParams(location.search).get("framing");
  if (asked) framing = asked;
  const framingLink = document.getElementById("framing");
  const labelFraming = () => {
    framingLink.textContent = framing === "full" ? "waist up" : "full body";
  };
  labelFraming();
  framingLink.addEventListener("click", (e) => {
    e.preventDefault();
    framing = framing === "full" ? "waist" : "full";
    if (window.KaiAvatar) window.KaiAvatar.setFraming(framing);
    try { localStorage.setItem("kai.framing", framing); } catch {}
    labelFraming();
  });
  boot({
    container: host,
    feed: true,
    framing,
    // Dock the wardrobe in the avatar's column: floating over the window, it
    // covered the chat whenever it was opened.
    hudContainer: document.querySelector(".stage"),
    // The avatar's feed is this page's only feed, so route its state into the
    // room lighting and the mood label that FACE_JS used to drive.
    onStatus: (s) => {
      if (s.connected !== undefined && window.onKaiLive) window.onKaiLive(s.connected);
      if (s.emotion && window.onKaiState) {
        window.onKaiState({ emotion: s.emotion, activity: s.activity });
      }
    },
    onError: () => note("Kai's avatar could not load."),
  })
    .then((avatar) => {
      if (avatar && avatar.vrm) host.classList.add("ready");
      else note("Kai's avatar could not load.");
    })
    .catch(() => note("Kai's avatar could not load."));
}
"""

PAGE: Final[str] = (
    '<!doctype html>\n<html lang="en">\n<head>\n'
    '<meta charset="utf-8">\n'
    '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
    "<title>Kai</title>\n" + _IMPORTMAP + "<style>" + _STYLE + "</style>\n</head>\n"
    "<body>\n"
    + _BODY
    + "<script>\n"
    + _JS
    + "\n</script>\n"
    + '<script type="module">\n'
    + _AVATAR_JS
    + "\n</script>\n</body>\n</html>\n"
)


def render() -> str:
    """The page. Constant: every value on it arrives from the bus or `/status`."""
    return PAGE
