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

from kai.backend.ui_theme import THEME_STYLE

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
  height: 100%; display: grid; grid-template-columns: minmax(0,1fr);
  width: 100%; gap: 1.15rem; padding: 1.15rem; margin: 0;
}
.shell.chat-open { grid-template-columns: minmax(0,1.25fr) minmax(360px,.8fr); }
.shell.layout-vertical.chat-open {
  grid-template-columns:minmax(0,1fr);
  grid-template-rows:minmax(0,1fr) minmax(0,1fr);
}
.shell.layout-horizontal.chat-open {
  grid-template-columns:minmax(0,1.25fr) minmax(320px,.8fr);
  grid-template-rows:minmax(0,1fr);
}
.shell:not(.chat-open) .talk { display: none; }
.shell:not(.chat-open) #stage { width: min(72vw, 740px); height: min(68vh, 760px); }
.stage-controls { display:flex; flex-wrap:wrap; justify-content:center; gap:.5rem;
  margin-top:.55rem; }
.stage-controls button, .settings-toggle, #settings-close, #sync-adopt {
  min-width:48px; min-height:48px; padding:.55rem .8rem; border:1px solid var(--edge);
  border-radius:14px; color:var(--ink); background:var(--panel); font:inherit;
  touch-action:manipulation; cursor:pointer;
}
.stage-controls button[aria-pressed="true"] { background:hsl(var(--mood) / .24); }
.settings-toggle { position:absolute; top:1rem; right:1rem; z-index:4; }
.settings-panel { position:fixed; inset:1rem 1rem 1rem auto;
  width:min(440px,calc(100vw - 2rem));
  padding:1rem; overflow-y:auto; z-index:20; background:var(--bg); }
.settings-panel[hidden] { display:none; }
.settings-panel header { display:flex; justify-content:space-between;
  align-items:center; }
.settings-panel label { display:flex; align-items:center; gap:.6rem; min-height:48px; }
.settings-panel select, .settings-panel input { min-height:44px; }
.settings-panel details { margin-top:1rem; }
#activity-status, #presence-status, #sync-status, #camera-indicator {
  font-size:.82rem; color:var(--muted); text-align:center;
}
#camera-indicator:not(:empty) { font-family:"IBM Plex Mono", monospace; }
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
  overflow-y:auto;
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
.tile[href] { min-height:44px; align-items:center; text-decoration:none; }
.tile[href]:focus-visible { outline:3px solid var(--kai-gold); outline-offset:2px; }
.links { margin-top: 1rem; display: flex; flex-wrap: wrap;
  justify-content: center; gap: .55rem; }
.links a {
  display: inline-flex; align-items: center; justify-content: center;
  min-width: 48px; min-height: 48px; padding: .65rem .9rem;
  color: var(--ink); text-decoration: none; font-size: .9rem;
  border: 1px solid var(--edge); border-radius: 14px;
  background: rgba(127,127,127,.08); touch-action: manipulation;
}
.links a:hover, .links a:focus-visible { background: hsl(var(--mood) / .18);
  outline: 2px solid hsl(var(--mood) / .55); }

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
.msg[data-device]::after { content:"via " attr(data-device); display:block;
  font: .66rem "IBM Plex Mono", monospace; color:var(--muted); }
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

.compose { display: flex; flex-wrap: wrap; gap: .55rem; padding: .7rem .8rem;
  align-items: flex-end;
  border-top: 1px solid var(--edge); }
#say {
  flex: 1; resize: none; min-height: 48px; max-height: 8.5rem; padding: .62rem .85rem;
  border-radius: 14px; border: 1px solid var(--edge);
  background: rgba(127,127,127,.07); color: var(--ink);
  font: inherit; line-height: 1.45;
}
#say:focus { outline: 2px solid hsl(var(--mood) / .55); outline-offset: 1px; }
#send {
  border: none; border-radius: 14px; min-width: 64px; min-height: 48px;
  padding: .62rem 1rem; cursor: pointer;
  background: hsl(var(--mood) / .92); color: #fff; font: inherit;
  font-weight: 500; transition: background 1.2s ease, opacity .2s ease;
}
#send:disabled { opacity: .45; cursor: default; }
#deep-think:disabled { opacity: .48; cursor: not-allowed; }
#deep-think-reason { flex-basis:100%; color:var(--muted); font-size:.78rem; }
#deep-think { border: 1px solid var(--edge); border-radius: 14px; min-height: 48px;
  padding: .55rem .8rem; cursor: pointer; background: rgba(127,127,127,.1);
  color: var(--ink); font: inherit; touch-action: manipulation; }
#new-chat {
  border: 1px solid var(--edge); border-radius: 14px; min-height: 48px;
  padding: .55rem .8rem; cursor: pointer; background: rgba(127,127,127,.1);
  color: var(--ink); font: inherit; touch-action: manipulation;
}
#new-chat:hover, #new-chat:focus-visible { background: hsl(var(--mood) / .18); }
#chat-list-toggle { border:1px solid var(--edge); border-radius:14px;
  min-height:48px; padding:.55rem .8rem; background:rgba(127,127,127,.1);
  color:var(--ink); font:inherit; touch-action:manipulation; cursor:pointer; }
#chat-list { max-height:15rem; overflow:auto; padding:.5rem .8rem;
  border-top:1px solid var(--edge); background:var(--kai-raised); }
#chat-list[hidden] { display:none; }
#chat-list h3 { margin:.2rem 0 .45rem; font:700 .82rem var(--kai-ui);
  color:var(--kai-forest); }
#chat-list button { display:block; width:100%; min-height:48px; margin:.25rem 0;
  border:1px solid var(--edge); border-radius:12px; background:var(--kai-surface);
  color:var(--ink); text-align:left; padding:.5rem .7rem; font:inherit; }
#chat-list button[aria-current="true"] { border-color:hsl(var(--mood) / .8);
  background:hsl(var(--mood) / .12); }
#mic {
  border: none; border-radius: 14px; min-width: 48px; min-height: 48px;
  padding: .62rem .72rem; cursor: pointer;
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
  display: flex; align-items: center; gap: .55rem; min-height: 48px;
  padding: .35rem .85rem;
  font-size: .92rem; color: var(--muted); touch-action: manipulation;
}
.lets input { width: 24px; height: 24px; accent-color: hsl(var(--mood) / .92); }
.lets select { min-height: 44px; padding: .3rem .5rem; }
.lets input:disabled + span { opacity: .5; }
.lets-row { display: flex; flex-wrap: wrap; }
.lets[hidden] { display: none; }
.followup-card { margin: .55rem 0; padding: .7rem; border: 1px solid var(--edge);
  border-radius: 14px; background: hsl(var(--mood) / .10); }
.followup-card[hidden] { display: none; }
.followup-card p { margin: .2rem 0 .6rem; }
.followup-actions { display: flex; flex-wrap: wrap; gap: .4rem; }
.followup-actions button, #followup-form button { min-height: 44px; min-width: 44px;
  padding: .4rem .7rem; touch-action: manipulation; }
.followup-actions input { min-height: 44px; }
#followup-form { display: flex; flex-wrap: wrap; gap: .4rem; align-items: center; }
#followup-form input { min-height: 44px; min-width: 10rem; flex: 1; }
/* Uncensored stays ticked across reloads; say so, so it is never on unnoticed. */
#adult-row:has(input:checked) {
  background: hsl(345 75% 55% / .14); border-radius: 6px; padding: 0 .4rem;
}
#adult-row:has(input:checked) span { color: hsl(345 65% 45%); font-weight: 600; }

@media (max-width: 860px) {
  body { overflow: auto; }
  .shell, .shell.chat-open { grid-template-columns: 1fr; height: auto; }
  .shell:not(.chat-open) { min-height:100vh; }
  #stage { width: min(70%, 260px); height: 42vh; }
  .shell:not(.chat-open) #stage { width:min(88vw,440px); height:55vh; }
  #stage.has-board { width: 100%; }
  .talk { height: 74vh; }
  .compose { flex-wrap: wrap; }
  #say { flex-basis: 100%; min-width: 0; }
}
@media (orientation: portrait) and (min-width: 861px) {
  .shell, .shell.chat-open { grid-template-columns: minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr) minmax(0, 1fr); }
  .stage, .talk { min-height: 0; }
  #stage { width: min(56vw, 620px); height: min(42vh, 760px); }
  .talk { padding: .7rem; }
}
@media (prefers-reduced-motion: reduce) {
  * { animation: none !important; transition: none !important; }
}
"""

_GAME_STYLE: Final[str] = """
/* A quiet character-menu language: paper, enamel, brass, and a room for Kai. */
[hidden] { display:none !important; }
:root {
  --bg: var(--kai-paper); --panel: var(--kai-surface);
  --edge: var(--kai-border); --ink: var(--kai-ink);
  --muted: var(--kai-muted); --faint: var(--kai-muted);
  --ok: var(--kai-good); --warn: var(--kai-gold); --dead: var(--kai-bad);
  --bubble-you: rgba(41, 93, 84, .13);
}
body {
  font-family: var(--kai-ui);
  background: var(--kai-paper);
}
body::before {
  background: radial-gradient(ellipse at 50% 38%, hsl(var(--mood) / .13), transparent
    60%),
    radial-gradient(circle at 8% 94%, rgba(173, 123, 58, .13), transparent 32%);
}
body::after {
  background: repeating-linear-gradient(90deg, transparent 0 96px,
      rgba(83, 67, 43, .025) 97px 98px),
    linear-gradient(140deg, rgba(255,255,255,.24), transparent 55%);
  mix-blend-mode: normal;
}
.shell { gap: .85rem; padding: .85rem; }
.glass {
  background: var(--kai-surface); border: 1px solid var(--kai-border);
  border-radius: 24px; box-shadow: var(--kai-shadow);
  backdrop-filter: none; -webkit-backdrop-filter: none;
}
.stage {
  justify-content: flex-start; gap: .25rem; padding: 4.5rem 1.1rem 1.15rem;
  background: radial-gradient(circle at 50% 34%, hsl(var(--mood) / .12), transparent
    42%),
    linear-gradient(155deg, var(--kai-raised), var(--kai-surface) 65%,
      var(--kai-paper));
  isolation: isolate;
}
.stage::before, .stage::after {
  content: ""; position: absolute; pointer-events: none; z-index: -1;
  border: 1px solid rgba(173,123,58,.3); border-radius: 25px;
}
.stage::before { inset: .48rem; }
.stage::after { inset: .8rem; border-color: rgba(173,123,58,.12); }
.room-head {
  position: absolute; top: 1.3rem; left: 1.55rem; right: 1.55rem;
  display: flex; align-items: center; justify-content: space-between; gap: .75rem;
  z-index: 5;
}
.room-identity { display: flex; align-items: center; gap: .7rem; }
.room-identity strong { display:block; font: 1.1rem/1.1 var(--kai-display); }
.room-actions { display:flex; gap:.5rem; align-items:center; }
#wardrobe-dock { position:relative; flex:none; width:130px; min-height:48px; }
.room-actions a, .settings-toggle {
  position: static; font-size: .85rem; text-decoration: none;
  display: inline-flex; align-items: center; justify-content: center;
  gap: .4rem; padding: .45rem .75rem; z-index: 4;
}
.room-actions a { color: var(--kai-ink); }
.settings-toggle { font-weight: 700; }
#stage {
  flex: none; width: min(78%, 540px); height: min(46vh, 460px);
  margin: .15rem auto .3rem; border-radius: 45% 45% 24px 24px;
  border: 1px solid rgba(173,123,58,.36);
  background: radial-gradient(ellipse at 50% 58%, hsl(var(--mood) / .2), transparent
    62%),
    linear-gradient(180deg, rgba(181,204,180,.16), rgba(236,214,168,.1));
  box-shadow: inset 0 -26px 40px rgba(88,73,48,.09),
    0 10px 25px rgba(85,67,37,.08);
  overflow: hidden;
}
#stage::before { content:""; position:absolute; inset: .65rem; pointer-events:none;
  border:1px solid rgba(173,123,58,.21); border-radius:inherit; }
.shell:not(.chat-open) #stage { width:min(72%, 580px); height:min(47vh, 480px); }
#stage.has-board { width:min(92%, 660px); }
.name { font: clamp(1.75rem, 2.7vw, 2.3rem)/1.1 var(--kai-display);
  color:var(--kai-ink); margin-top:.15rem; }
.mood { color:var(--kai-forest); letter-spacing:.16em; font-weight:700; }
.room-state { display:flex; flex-wrap:wrap; gap:.2rem .7rem; justify-content:center;
  align-items:center; margin:.35rem 0 .55rem; font-size:.78rem;
    color:var(--kai-muted); }
.room-state > * { margin:0; }
#camera-indicator { color:var(--kai-forest); }
.settings-panel #sync-status, .settings-panel #presence-status {
  text-align:left; margin:.25rem 0; color:var(--kai-muted);
}
.stage-controls {
  width:min(100%, 950px); display:grid; grid-template-columns:repeat(3,minmax(0,1fr));
  gap:.55rem; margin:.35rem auto .15rem; align-items:stretch;
}
.control-group {
  padding:.65rem; border:1px solid var(--kai-border); border-radius:18px;
  background:rgba(255,255,255,.22); min-width:0;
}
.control-group h2 { margin:0 0 .5rem; color:var(--kai-forest);
  font:700 .68rem/1.2 var(--kai-ui); letter-spacing:.15em; text-transform:uppercase; }
.control-row { display:flex; flex-wrap:wrap; gap:.4rem; }
.stage-controls button { display:inline-flex; align-items:center;
  justify-content:center;
  gap:.35rem; min-height:54px; flex:1 1 auto; padding:.45rem .65rem;
  border-radius:12px; font-weight:700; line-height:1.15; white-space:nowrap; }
.stage-controls button[aria-pressed="true"] {
  background:rgba(173,123,58,.18); border-color:var(--kai-gold);
}
.stage-controls button.tapped { background:rgba(173,123,58,.22);
  border-color:var(--kai-gold); transform:translateY(1px); }
.stage-controls button, .room-actions .kai-button, .settings-panel button,
.settings-panel select, .settings-panel input, .talk button {
  transition:background-color .18s ease, border-color .18s ease,
    box-shadow .18s ease, transform .18s ease;
}
.stage-controls button:focus-visible, .room-actions .kai-button:focus-visible,
.settings-panel button:focus-visible, .settings-panel select:focus-visible,
.settings-panel input:focus-visible, .talk button:focus-visible,
#say:focus-visible {
  outline:3px solid var(--kai-gold); outline-offset:2px;
}
.stage-controls button:active, .settings-panel button:active, .talk button:active {
  transform:translateY(1px);
}
.settings-nav { display:grid; grid-template-columns:repeat(5,minmax(0,1fr));
  gap:.35rem; position:sticky; top:-1.4rem; z-index:2; padding:.55rem 0;
  margin:.2rem 0 .55rem; background:var(--kai-surface); }
.settings-nav button { min-height:46px; padding:.35rem .5rem;
  border:1px solid var(--kai-border);
  border-radius:12px; color:var(--kai-muted); background:var(--kai-raised);
  font:700 .78rem/1.15 var(--kai-ui); cursor:pointer; touch-action:manipulation; }
.settings-nav button[aria-selected="true"] { color:var(--kai-surface);
  background:var(--kai-forest);
  border-color:var(--kai-forest); }
.settings-section[hidden] { display:none; }
.settings-section { scroll-margin-top:4.4rem; }
.ui-check-card { padding:.75rem; border-radius:15px;
  background:var(--kai-raised); border:1px solid var(--kai-border); }
.ui-check-card h4 { margin:.3rem 0; font:1.25rem/1.2 var(--kai-display); }
.ui-check-card p { margin:.45rem 0; }
.ui-check-choices, .ui-check-nav { display:flex; flex-wrap:wrap; gap:.4rem;
  margin:.6rem 0; }
.ui-check-choices button, .ui-check-nav button { min-height:48px;
  min-width:86px; flex:1 1 auto; padding:.4rem .65rem;
  border:1px solid var(--kai-border); border-radius:12px;
  color:var(--kai-ink); background:var(--kai-surface);
  font:700 .82rem/1.2 var(--kai-ui); cursor:pointer; }
.ui-check-choices button[aria-pressed="true"] {
  color:var(--kai-surface); background:var(--kai-forest);
  border-color:var(--kai-forest); }
.ui-check-card textarea { box-sizing:border-box; width:100%; min-height:72px;
  padding:.55rem; border:1px solid var(--kai-border);
  border-radius:10px; background:var(--kai-surface);
  color:var(--kai-ink); font:inherit; resize:vertical; }
#ui-check-summary { white-space:pre-wrap; overflow-wrap:anywhere;
  font:.78rem/1.4 var(--kai-ui); }
.control-icon { display:inline-grid; place-items:center; width:1.25rem;
  color:var(--kai-forest); font:1.2rem/1 var(--kai-display); }
#touch-feedback { min-height:1.25rem; color:var(--kai-forest);
  font:.78rem/1.3 var(--kai-ui); text-align:center; }
.followup-card { width:min(100%, 800px); background:var(--kai-raised);
  border-color:var(--kai-gold); box-shadow:var(--kai-shadow); }
.followup-actions button { color:var(--kai-ink); background:var(--kai-surface);
  border:1px solid var(--kai-border); border-radius:10px; }
.settings-panel {
  border:1px solid var(--kai-border); border-radius:22px 0 0 22px;
  background:var(--kai-surface); box-shadow:-22px 0 60px rgba(31,49,40,.28);
  padding:1.4rem; width:min(500px,calc(100vw - 1rem));
}
.settings-panel h2 { margin:0; font:2rem/1.1 var(--kai-display); }
.settings-panel label { justify-content:space-between; gap:1rem; }
.settings-panel select, .settings-panel input {
  color:var(--kai-ink); background:var(--kai-raised);
  border:1px solid var(--kai-border); border-radius:9px; padding:.3rem .55rem;
}
.settings-panel .tiles { justify-content:flex-start; margin:.8rem 0; }
.settings-panel .links { justify-content:flex-start; }
.settings-panel .links a { background:var(--kai-raised);
  border-color:var(--kai-border); }
.settings-section { margin-top:1.15rem; padding-top:.85rem;
  border-top:1px solid var(--kai-border); }
.settings-section h3 { margin:0 0 .55rem; font:1.2rem/1.2 var(--kai-display); }
.talk { border-color:var(--kai-border); background:var(--kai-surface); }
.talk-head { display:flex; align-items:center; justify-content:space-between; gap:.5rem;
  padding:.7rem .9rem; border-bottom:1px solid var(--kai-border); }
.talk-head h2 { margin:.1rem 0 0; font:1.45rem/1.1 var(--kai-display); }
.talk-head button { font:inherit; padding:.4rem .7rem; cursor:pointer; }
#log { padding:1rem; }
.msg { border-radius:15px; }
.msg.kai { background:var(--kai-raised); border-color:var(--kai-border); }
.msg.you { background:rgba(41,93,84,.13); border-color:var(--kai-border); }
.compose { background:var(--kai-raised); border-color:var(--kai-border); }
#say { background:var(--kai-surface); border-color:var(--kai-border); }
#send { background:var(--kai-forest); color:var(--kai-surface); font-weight:700; }
#send:hover { background:var(--kai-forest-hover); }
#deep-think { border-color:var(--kai-gold); color:var(--kai-ink);
  background:rgba(173,123,58,.16); font-weight:700; }
#mic, #new-chat { background:var(--kai-surface); border:1px solid var(--kai-border); }
#mic.recording { background:var(--kai-coral); color:#fff; }
@media (min-width: 861px) and (orientation: landscape) {
  .shell.chat-open { grid-template-columns:minmax(0,1.22fr) minmax(340px,.78fr); }
  .shell.chat-open #stage { height:min(35vh,360px); width:min(76%,420px); }
  .shell.chat-open .stage-controls { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .shell.chat-open .control-group:last-child { grid-column:1 / -1; }
}
@media (max-width: 860px), (orientation: portrait) {
  body { overflow:auto; }
  .shell, .shell.chat-open, .shell.layout-horizontal.chat-open,
  .shell.layout-vertical.chat-open { display:grid; grid-template-columns:1fr;
    grid-template-rows:auto auto; height:auto; }
  .stage { min-height:min(100svh, 820px); }
  .shell:not(.chat-open) #stage, #stage { width:min(80%, 490px);
    height:min(43vh,490px); }
  .stage-controls { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .control-group:last-child { grid-column:1 / -1; }
  .talk { min-height:70vh; height:auto; }
  #log { min-height:30vh; }
  .compose #say { flex-basis:100%; }
}
@media (max-width: 560px) {
  .shell { padding:.35rem; }
  .stage { padding:4.4rem .7rem 1rem; border-radius:17px; }
  .room-head { left:1.1rem; right:1.1rem; }
  .room-actions a { font-size:0; width:48px; }
  .room-actions a::before { content:"◈"; font-size:1.2rem; }
  #wardrobe-dock { width:48px; }
  #wardrobe-dock .kai-hud.collapsed header { justify-content:center; padding:0;
    min-height:48px; }
  #wardrobe-dock .kai-hud.collapsed header b,
  #wardrobe-dock .kai-hud.collapsed header .dot,
  #wardrobe-dock .kai-hud.collapsed header .chev { display:none; }
  .stage-controls { grid-template-columns:1fr; }
  .control-group:last-child { grid-column:auto; }
  .settings-panel { inset:.25rem; width:auto; border-radius:17px; }
}
@media (prefers-reduced-motion: reduce) {
  #avatar3d, #stage, body::before, body::after, .stage-controls button {
    transition:none !important; animation:none !important; }
}
/* Presence takes the room; the menu and touch dock occupy its edges. */
.stage { padding:.85rem; gap:.55rem; }
.room-head { position:relative; inset:auto; width:100%; flex:none; flex-wrap:wrap; }
.room-actions { margin-left:auto; }
.shell:not(.chat-open) #stage, .shell.chat-open #stage, #stage {
  width:100%; height:calc(100svh - 220px); min-height:340px; max-width:none;
  border-radius:22px; margin:0; flex:1 0 auto;
}
#stage.has-board { width:100%; }
.scene-caption { position:absolute; left:1rem; bottom:.8rem; z-index:2;
  max-width:48%; pointer-events:none; padding:.45rem .65rem; border-radius:14px;
  background:var(--kai-surface); opacity:.93; }
.scene-caption .name { font-size:1.3rem; margin:0; }
.scene-caption .mood { font-size:.65rem; }
.scene-caption .room-state { justify-content:flex-start; margin:.25rem 0 0; }
.scene-caption #touch-feedback { min-height:0; text-align:left; }
.room-info { position:absolute; top:.8rem; left:1rem; z-index:2; pointer-events:none;
  max-width:80%; color:var(--kai-ink); }
#room-clock { display:flex; flex-direction:column; padding:.55rem .8rem;
  border:1px solid var(--kai-border); border-radius:14px;
  background:var(--kai-surface); opacity:.94; }
#room-time { font:1.6rem/1.1 var(--kai-display); font-variant-numeric:tabular-nums; }
#room-date { font-size:.8rem; }
#room-zone { font-size:.6rem; color:var(--kai-muted); }
#room-connection { display:block; margin-top:.3rem; padding:.25rem .5rem;
  border-radius:8px; background:var(--kai-surface); font-size:.7rem; }
#room-connection[data-state="stale"] { color:var(--kai-gold);
  border:1px dashed currentColor; }
#room-connection[data-state="unknown"] { color:var(--kai-muted); }
#room-connection[data-state="unavailable"] { color:var(--kai-bad); }
.stage-controls { width:100%; margin:0; flex:none; }
.settings-panel #room-info-note { color:var(--kai-bad); font-size:.8rem; }
@media (min-width:700px) {
  .shell:not(.chat-open) .stage-controls {
    grid-template-columns:repeat(3,minmax(0,1fr)); }
  .shell:not(.chat-open) .control-group:last-child { grid-column:auto; }
}
@media (max-width:860px), (orientation:portrait) {
  .stage { min-height:calc(100svh - 1.7rem); }
  .shell:not(.chat-open) #stage { height:calc(100svh - 300px); }
  .shell.chat-open #stage { height:65svh; }
}
@media (max-width:560px) {
  .shell.chat-open { grid-template-rows:minmax(0,24%) minmax(0,76%); }
  .talk-head > div:last-child { display:flex; flex:none; gap:.2rem; }
  .talk-head button { padding:.3rem .45rem; font-size:.78rem; }
  .stage { padding:.6rem; }
  .room-head { gap:.5rem; }
  .room-identity { gap:.4rem; }
  .room-identity .kai-emblem { display:none; }
  .room-actions { gap:.35rem; }
  .shell:not(.chat-open) #stage { height:70svh; }
  .scene-caption { left:.5rem; bottom:.5rem; max-width:65%; }
  .room-info { left:.5rem; top:.5rem; }
  #room-time { font-size:1.25rem; }
}
/* The kiosk is one room, not a scrolling dashboard. The menu gets its own
   surface and the stage resizes so Kai stays in view while it is open. */
body { overflow:hidden; }
.shell, .shell.chat-open { height:100svh; min-height:0; overflow:hidden; }
.stage { min-height:0; overflow:hidden; }
.stage::before, .stage::after, #stage::before { display:none; }
.room-head { min-height:48px; }
.room-actions #wardrobe-open { min-height:48px; }
.shell:not(.chat-open) #stage, .shell.chat-open #stage, #stage {
  flex:1 1 auto; min-height:0; height:auto; width:100%;
}
.stage-controls {
  display:grid; grid-template-columns:repeat(7,minmax(0,1fr)); gap:.45rem;
  width:100%; padding:.45rem; border:1px solid rgba(173,123,58,.3);
  border-radius:20px;
  background:linear-gradient(145deg,rgba(255,253,247,.96),rgba(242,234,216,.94));
  box-shadow:0 12px 28px rgba(48,58,46,.12),inset 0 1px rgba(255,255,255,.85);
}
.control-group, .control-row { display:contents; }
.control-group h2 { display:none; }
.stage-controls button {
  min-width:0; min-height:62px; padding:.45rem .4rem; white-space:normal;
  flex-direction:column; gap:.15rem; border-radius:15px;
  border-color:transparent; background:rgba(255,255,255,.58);
  box-shadow:0 2px 7px rgba(49,62,49,.08);
  font-size:.88rem; line-height:1.1;
}
.stage-controls button:hover { background:var(--kai-surface);
  border-color:var(--kai-border);
  box-shadow:0 5px 14px rgba(49,62,49,.13); transform:translateY(-1px); }
.stage-controls button[aria-pressed="true"] {
  color:var(--kai-surface); background:var(--kai-forest);
  border-color:var(--kai-forest); }
.stage-controls button[aria-pressed="true"] .control-icon { color:inherit; }
.stage-controls .control-icon { height:1.35rem; font-size:1.3rem; }
.stage-controls button:disabled { opacity:.5; cursor:not-allowed; box-shadow:none; }
.scene-caption { max-width:min(48%,340px); }
.settings-panel { inset:.5rem .5rem .5rem auto; width:min(440px,44vw);
  max-width:none; overflow:auto; }
.shell.menu-open { padding-right:calc(min(440px,44vw) + 1rem); }
.shell.menu-open .stage-controls { display:none; }
#settings-panel #wardrobe-dock { width:100%; min-height:0; }
#settings-panel #wardrobe-dock .kai-hud.docked:not(.collapsed) {
  position:relative; top:auto; right:auto; width:100%; max-height:32svh;
  box-shadow:none; }
#settings-panel #wardrobe-dock .kai-hud.docked .body { overflow:auto; }
#settings-panel #wardrobe-dock .kai-hud.docked .scenes button,
#settings-panel #wardrobe-dock .kai-hud.docked .personas button,
#settings-panel #wardrobe-dock .kai-hud.docked .presets button {
  color:var(--kai-ink); background:var(--kai-raised); border-color:var(--kai-border); }
#settings-panel #wardrobe-dock .kai-hud.docked .scenes button[aria-pressed="true"],
#settings-panel #wardrobe-dock .kai-hud.docked .personas button[aria-pressed="true"],
#settings-panel #wardrobe-dock .kai-hud.docked .sets button[aria-pressed="true"],
#settings-panel #wardrobe-dock .kai-hud.docked .presets button.save {
  color:var(--kai-surface); background:var(--kai-forest);
    border-color:var(--kai-forest); }
#settings-panel #wardrobe-dock .kai-hud.docked
  .scenes button:not([aria-pressed="true"]):not(:disabled):hover,
#settings-panel #wardrobe-dock .kai-hud.docked
  .personas button:not([aria-pressed="true"]):not(:disabled):hover,
#settings-panel #wardrobe-dock .kai-hud.docked
  .sets button:not([aria-pressed="true"]):not(:disabled):hover,
#settings-panel #wardrobe-dock .kai-hud.docked
  .presets button:not(.save):not(:disabled):hover {
  background:var(--kai-surface); }
#settings-panel #wardrobe-dock .kai-hud button:disabled {
  opacity:.55; cursor:not-allowed; }
#settings-panel #wardrobe-dock .kai-hud header:focus-visible,
#settings-panel #wardrobe-dock .kai-hud button:focus-visible,
#settings-panel #wardrobe-dock .kai-hud select:focus-visible,
#settings-panel #wardrobe-dock .kai-hud input:focus-visible,
.settings-panel summary:focus-visible, .settings-panel a:focus-visible {
  outline:3px solid var(--kai-gold); outline-offset:2px; }
.settings-panel textarea:focus-visible {
  outline:3px solid var(--kai-gold); outline-offset:2px; }
#settings-panel #wardrobe-dock .kai-hud button,
#settings-panel #wardrobe-dock .kai-hud select,
#settings-panel #wardrobe-dock .kai-hud header { min-height:44px; }
#avatar-loading { position:absolute; left:50%; top:50%; transform:translate(-50%,-50%);
  z-index:1; padding:.7rem 1rem; border-radius:14px; background:var(--kai-surface);
  color:var(--kai-ink); text-align:center; max-width:80%; }
#avatar-loading[hidden] { display:none; }
#voice-state { font:.72rem/1.25 var(--kai-ui); color:var(--kai-muted); }
#voice-state[data-state="listening"], #voice-state[data-state="speaking"] {
  color:var(--kai-forest); font-weight:700; }
#voice-state[data-state="unavailable"] { color:var(--kai-bad); }
#log.empty-state { align-items:center; justify-content:center; }
#log.empty-state .empty { margin:0; font:1.15rem/1.35 var(--kai-display);
  color:var(--kai-ink); font-style:normal; }
.conversation-starters { display:flex; flex-wrap:wrap; justify-content:center;
  gap:.55rem; width:min(100%,680px); margin:.3rem auto; }
.conversation-starters button { min-height:54px; flex:0 1 auto; padding:.65rem .9rem;
  border:1px solid var(--kai-border); border-radius:15px; color:var(--kai-ink);
  background:var(--kai-raised); font:600 .9rem/1.2 var(--kai-ui); cursor:pointer;
  touch-action:manipulation; }
.conversation-starters button:hover { background:var(--kai-surface);
  border-color:var(--kai-forest); }
#stage::before {
  display:block; inset:0; z-index:1; border:0; border-radius:inherit;
  background:linear-gradient(180deg,rgba(255,250,235,.07),transparent 36%,
    rgba(48,52,43,.08)),radial-gradient(ellipse at 50% 44%,transparent 52%,
    rgba(37,48,47,.15) 100%);
}
#avatar3d { z-index:0; }
.room-info, .scene-caption { z-index:2; }
.settings-panel.look-open { display:flex; flex-direction:column; overflow:hidden; }
.settings-panel.look-open #settings-look {
  display:flex; flex:1 1 auto; flex-direction:column;
  min-height:0; overflow:hidden; }
.settings-panel.look-open #settings-look h3 { flex:none; }
.settings-panel.look-open #wardrobe-dock { display:flex; flex:1 1 auto; min-height:0; }
.settings-panel.look-open #wardrobe-dock .kai-hud.docked:not(.collapsed) {
  display:flex; flex:1 1 auto; height:100%; min-height:0; max-height:none; }
.settings-panel.look-open #wardrobe-dock .kai-hud.docked .body {
  flex:1 1 auto; min-height:0; overflow-y:auto; }
@media (max-width:860px), (orientation:portrait) {
  .shell, .shell.chat-open, .shell.layout-horizontal.chat-open,
  .shell.layout-vertical.chat-open { display:grid; grid-template-columns:1fr;
    grid-template-rows:minmax(0,1fr); height:100svh; }
  .stage { min-height:0; padding:.6rem; }
  .shell:not(.chat-open) #stage, .shell.chat-open #stage { height:auto; }
  .shell.chat-open { grid-template-rows:minmax(0,42%) minmax(0,58%); }
  .shell.chat-open .stage-controls { display:none; }
  .talk { min-height:0; height:auto; overflow:hidden; }
  #log { min-height:0; overflow:auto; }
  .shell.menu-open { height:38svh; padding-right:.5rem; }
  .shell.menu-open .stage { height:100%; }
  .settings-panel { inset:auto .5rem .5rem; width:auto; height:calc(62svh - .75rem);
    border-radius:20px; padding:.85rem; }
  .stage-controls { grid-template-columns:repeat(4,minmax(0,1fr)); gap:.38rem;
    padding:.38rem; }
  .stage-controls button { min-height:58px; font-size:.84rem; }
}
@media (max-width:560px) {
  .room-actions #wardrobe-open { font-size:.75rem; padding:.25rem .4rem; }
  .stage-controls { grid-template-columns:repeat(4,minmax(0,1fr));
    gap:.25rem; padding:.3rem; }
  .stage-controls button { min-height:54px; padding:.3rem .1rem; font-size:.76rem; }
  .stage-controls .control-icon { font-size:1.15rem; }
  .conversation-starters { display:grid; grid-template-columns:1fr; width:100%; }
  .scene-caption { max-width:65%; }
  .settings-nav { gap:.25rem; }
  .settings-nav button { padding:.25rem .2rem; font-size:.7rem; }
}
@media (prefers-reduced-motion: reduce) {
  .stage-controls button, .room-actions .kai-button, .settings-panel button,
  .settings-panel select, .settings-panel input, .talk button {
    transition:none !important; animation:none !important; }
}
/* Companion layout: one generous character stage, with navigation and actions
   at its edges. These rules deliberately win over the older dashboard layout. */
.shell { gap:.65rem; padding:.65rem; max-width:1800px; margin-inline:auto; }
.stage { gap:.45rem; padding:.6rem; min-width:0; }
.room-head { gap:.5rem; padding:.15rem .25rem; }
.room-identity strong { font-size:1.2rem; }
.room-actions .kai-button { min-height:48px; white-space:nowrap; }
.view-switch { align-self:center; display:flex; gap:.25rem; padding:.25rem;
  border:1px solid var(--kai-border); border-radius:999px;
  background:rgba(255,253,247,.83); }
.view-switch button, .view-switch a { display:inline-flex; align-items:center;
  justify-content:center; min-height:44px; min-width:90px; padding:.45rem .85rem;
  border:1px solid transparent; border-radius:999px; color:var(--kai-forest);
  background:transparent; font:700 .83rem/1.15 var(--kai-ui);
  text-decoration:none; cursor:pointer; touch-action:manipulation; }
.view-switch button[aria-pressed="true"] { color:var(--kai-surface);
  background:var(--kai-forest); }
.view-switch button:hover:not([aria-pressed="true"]),
.view-switch a:hover { background:var(--kai-raised); }
.view-switch :focus-visible, .scene-shortcut select:focus-visible,
.conversation-starters button:focus-visible { outline:3px solid var(--kai-gold);
  outline-offset:2px; }
.shell:not(.chat-open) #stage, .shell.chat-open #stage, #stage {
  flex:1 1 0; min-height:0; height:auto; width:100%; margin:0;
  border-radius:20px; border-color:rgba(173,123,58,.25);
  box-shadow:0 13px 26px rgba(41,54,45,.13), inset 0 -1px rgba(255,255,255,.35); }
#stage::before { display:block; inset:0; border:0; z-index:1; border-radius:inherit;
  background:linear-gradient(180deg,rgba(14,28,34,.09),transparent 28%,
    transparent 70%,rgba(18,33,37,.13)); }
#stage:not(.has-scene) { background:
  radial-gradient(ellipse at 50% 91%,rgba(70,98,85,.22),transparent 46%),
  radial-gradient(circle at 50% 27%,rgba(255,248,219,.74),transparent 53%),
  linear-gradient(155deg,#d4e2dc 2%,#f0e7d5 54%,#c7d3bf); }
.room-info { top:.75rem; left:.75rem; max-width:min(40%,300px); }
#room-clock { padding:.42rem .65rem; background:rgba(255,250,239,.89);
  box-shadow:0 4px 14px rgba(25,37,34,.11); }
#room-time { font-size:1.25rem; }
#room-zone { display:none; }
#room-connection { max-width:260px; overflow-wrap:anywhere;
  background:rgba(255,250,239,.89); }
.scene-caption { left:.75rem; bottom:.75rem; max-width:min(45%,300px);
  padding:.4rem .6rem; background:rgba(255,250,239,.88);
  box-shadow:0 4px 14px rgba(25,37,34,.1); }
.scene-caption .name { font-size:1.18rem; }
.scene-shortcut { position:absolute; right:.75rem; top:.75rem; z-index:3;
  display:grid; gap:.15rem; width:min(35%,188px); padding:.45rem .55rem;
  border:1px solid rgba(255,255,255,.62); border-radius:14px;
  background:rgba(255,250,239,.9); box-shadow:0 6px 18px rgba(25,37,34,.16); }
.scene-shortcut label { color:var(--kai-muted); font:700 .64rem/1 var(--kai-ui);
  letter-spacing:.1em; text-transform:uppercase; }
.scene-shortcut select { width:100%; min-width:0; min-height:44px;
  border:1px solid var(--kai-border); border-radius:10px;
  color:var(--kai-ink); background:var(--kai-surface);
  font:700 .85rem var(--kai-ui); cursor:pointer; }
.scene-shortcut select:disabled { opacity:.65; cursor:default; }
#scene-switch-status { font:.65rem/1.2 var(--kai-ui); color:var(--kai-forest); }
.stage-controls, .shell:not(.chat-open) .stage-controls {
  grid-template-columns:repeat(7,minmax(0,1fr)); gap:.4rem;
  padding:.4rem; border-radius:18px; }
.stage-controls button { min-height:64px; overflow-wrap:anywhere; }
.stage-controls button:disabled { opacity:.48; background:var(--kai-raised);
  color:var(--kai-muted); }
.shell.chat-open { grid-template-columns:minmax(0,1.25fr) minmax(360px,.82fr); }
.shell.chat-open .stage-controls { display:none; }
.shell.layout-vertical.chat-open { grid-template-columns:minmax(0,1fr); }
.talk { min-width:0; overflow:hidden; }
.talk-head { flex:none; }
.talk-head button { min-height:44px; }
#log { min-height:0; }
#log.empty-state { align-items:center; justify-content:center; }
.conversation-starters { display:grid; grid-template-columns:repeat(2,minmax(0,1fr));
  width:min(100%,430px); }
.conversation-starters button { text-align:left; min-height:56px; }
.compose { flex:none; gap:.4rem; padding:.55rem; }
.compose button { min-height:48px; }
@media (min-width:861px) and (orientation:landscape) {
  .shell.chat-open:not(.layout-vertical) .compose #say {
    flex:1 1 100%; width:100%; min-width:0;
  }
}
.conversation-title { min-width:0; }
#conversation-status { margin:.2rem 0 0; min-height:1em; max-width:100%;
  color:var(--kai-muted); font: .7rem/1.3 var(--kai-ui); overflow-wrap:anywhere; }
#conversation-status[data-state="busy"] { color:var(--kai-forest); }
#conversation-status[data-state="warning"] { color:var(--warn); }
.retry-send { display:block; width:max-content; min-height:44px; margin:.55rem 0 0;
  padding:.35rem .75rem; border:1px solid var(--kai-border); border-radius:11px;
  color:var(--kai-ink); background:var(--kai-surface); font:600 .82rem var(--kai-ui);
  cursor:pointer; touch-action:manipulation; }
.retry-send:hover, .retry-send:focus-visible { background:var(--kai-raised); }
.memory-context { margin-top:.5rem; font:.75rem/1.4 var(--kai-ui); }
.memory-context summary { min-height:44px; display:flex; align-items:center;
  color:var(--kai-forest); cursor:pointer; }
.memory-context ul { margin:.15rem 0 .25rem; padding-left:1.2rem; }
.memory-context li { margin:.4rem 0; overflow-wrap:anywhere; }
.memory-review { margin:1rem 0; border-top:1px solid var(--kai-border); }
.memory-review > summary { min-height:48px; display:flex; align-items:center;
  color:var(--kai-forest); font-weight:700; cursor:pointer; }
.memory-review p { font-size:.8rem; line-height:1.4; }
.memory-review label { display:block; }
.memory-review label.lets { display:flex; align-items:center;
  justify-content:flex-start; min-height:48px; gap:.65rem;
  cursor:pointer; touch-action:manipulation; }
.memory-review label.lets input[type="checkbox"] { flex:none; width:24px;
  height:24px; min-height:24px; accent-color:var(--kai-forest); }
#memory-learning-save { min-height:48px; padding:.6rem .85rem;
  color:var(--kai-ink); background:var(--kai-raised);
  border:1px solid var(--kai-border); border-radius:11px;
  font:700 .85rem var(--kai-ui); cursor:pointer; touch-action:manipulation; }
#memory-learning-save:disabled { opacity:.55; cursor:default; }
#memory-token, .memory-edit { box-sizing:border-box; width:100%; min-height:46px;
  color:var(--kai-ink); background:var(--kai-surface);
  border:1px solid var(--kai-border); border-radius:10px; padding:.5rem; }
.memory-edit { min-height:86px; resize:vertical; font:inherit; }
.memory-actions { display:flex; flex-wrap:wrap; gap:.4rem; margin:.45rem 0; }
.memory-actions button { min-height:44px; padding:.35rem .65rem;
  color:var(--kai-ink); background:var(--kai-raised);
  border:1px solid var(--kai-border); border-radius:11px;
  font:700 .8rem var(--kai-ui); cursor:pointer; }
.memory-actions button:hover { background:var(--kai-surface); }
.memory-actions button:disabled { opacity:.55; cursor:default; }
.memory-checkin-form { display:grid; gap:.5rem; padding:.65rem;
  border:1px solid var(--kai-border); border-radius:11px; }
.memory-checkin-form[hidden] { display:none; }
.memory-checkin-form label { display:grid; gap:.2rem; }
.memory-checkin-form input { min-height:44px; width:100%; padding:.35rem .5rem;
  border:1px solid var(--kai-border); border-radius:9px; font:inherit; }
.memory-checkin-form button { min-height:44px; padding:.35rem .65rem;
  color:var(--kai-ink); background:var(--kai-raised);
  border:1px solid var(--kai-border); border-radius:10px;
  font:700 .8rem var(--kai-ui); }
.memory-item { padding:.65rem 0; border-top:1px solid var(--kai-border);
  overflow-wrap:anywhere; }
.memory-item-target { outline:2px solid var(--glow);
  outline-offset:.25rem; border-radius:.4rem; }
.memory-checkin { margin-top:.65rem; padding:.55rem .7rem;
  border:1px solid var(--edge); border-radius:12px; background:var(--panel);
  font:.78rem/1.4 var(--kai-ui); }
.memory-checkin p { margin:.15rem 0 .4rem; }
.memory-checkin-actions { display:flex; flex-wrap:wrap; gap:.4rem; }
.memory-checkin-actions button { min-height:44px; padding:.35rem .65rem;
  color:var(--kai-ink); background:var(--kai-raised);
  border:1px solid var(--kai-border); border-radius:10px;
  font:700 .78rem var(--kai-ui); cursor:pointer; touch-action:manipulation; }
.memory-item p { margin:.3rem 0; }
.memory-item small { color:var(--kai-muted); }
.settings-panel, .settings-panel.look-open { overflow-y:auto;
  overscroll-behavior:contain; }
.settings-panel.look-open #settings-look,
.settings-panel.look-open #wardrobe-dock,
.settings-panel.look-open #wardrobe-dock .kai-hud.docked:not(.collapsed) {
  display:block; height:auto; max-height:none; min-height:0; }
.settings-panel.look-open #settings-look,
.settings-panel.look-open #wardrobe-dock .kai-hud.docked .body,
#settings-panel #wardrobe-dock .kai-hud.docked .body,
#settings-panel #wardrobe-dock .kai-hud .meshes { overflow:visible; max-height:none; }
#settings-panel #wardrobe-dock .kai-hud.docked:not(.collapsed) {
  position:relative; top:auto; right:auto; width:100%; max-height:none; }
.settings-panel { width:min(420px,34vw); }
.shell.menu-open { padding-right:calc(min(420px,34vw) + 1rem); }
@media (max-width:860px), (orientation:portrait) {
  .shell, .shell.chat-open, .shell.layout-horizontal.chat-open,
  .shell.layout-vertical.chat-open { display:grid; grid-template-columns:minmax(0,1fr);
    grid-template-rows:minmax(0,1fr); height:100svh; }
  .shell.chat-open { grid-template-rows:minmax(0,44%) minmax(0,56%); }
  .stage { min-height:0; }
  .stage-controls, .shell:not(.chat-open) .stage-controls {
    grid-template-columns:repeat(4,minmax(0,1fr)); }
  .shell.menu-open { height:calc(100svh - var(--settings-height, 53svh) - .65rem);
    min-height:0; padding-right:.65rem; }
  .settings-panel { inset:auto .65rem .65rem; width:auto;
    height:auto; max-height:calc(53svh - .7rem); border-radius:20px; }
  .conversation-starters { grid-template-columns:repeat(2,minmax(0,1fr)); }
}
@media (max-width:560px) {
  .room-head { flex-wrap:wrap; }
  .shell.chat-open .room-identity, .shell.menu-open .room-identity { display:none; }
  .room-actions { width:100%; justify-content:space-between; }
  .room-actions .kai-button { flex:1 1 0; min-width:0; padding:.35rem; }
  .room-actions a { font-size:.76rem; width:auto; }
  .room-actions a::before { display:none; }
  .view-switch { width:100%; justify-content:space-around; }
  .view-switch button, .view-switch a { min-width:0; flex:1; padding:.35rem .2rem;
    font-size:.72rem; }
  .stage-controls button { min-height:62px; font-size:.78rem; }
  .scene-shortcut { width:min(43%,155px); right:.45rem; top:.45rem; }
  .room-info { left:.45rem; top:.45rem; }
  .scene-caption { left:.45rem; bottom:.45rem; max-width:64%; }
  .shell.chat-open .scene-caption, .shell.chat-open .room-info,
  .shell.chat-open .scene-shortcut, .shell.menu-open .scene-caption,
  .shell.menu-open .room-info, .shell.menu-open .scene-shortcut { display:none; }
  #log.empty-state { justify-content:flex-start; }
  .conversation-starters { grid-template-columns:1fr; }
  .compose { display:grid; grid-template-columns:44px minmax(0,1fr) 60px 98px;
    gap:.25rem; padding:.4rem; }
  .compose #say { grid-column:1 / -1; width:100%; min-height:44px;
    flex-basis:auto; }
  .compose button { min-width:0; padding:.3rem; font-size:.76rem; }
  #mic { min-width:44px; padding:.3rem; }
  .compose #deep-think { grid-column:1 / 3; }
  .compose #deep-think-reason { grid-column:3 / 5; align-self:center; }
}
"""

_BODY: Final[str] = """
<div class="shell">
  <section class="glass stage">
    <header class="room-head">
      <div class="room-identity"><span class="kai-emblem" aria-hidden="true">✦</span>
        <div><span class="kai-kicker">Companion</span><strong>Kai's
          room</strong></div></div>
      <div class="room-actions">
        <a class="kai-button" href="/console" aria-label="Open system status">System
          status</a>
        <button type="button" class="kai-button" id="wardrobe-open"
          aria-controls="settings-panel" aria-expanded="false">Wardrobe</button>
        <button type="button" class="kai-button settings-toggle" id="settings-open"
          aria-label="Open settings" aria-controls="settings-panel"
          aria-expanded="false">Settings</button>
      </div>
    </header>
    <nav class="view-switch" aria-label="Kai views">
      <button type="button" id="view-room" aria-pressed="true">Room</button>
      <button type="button" id="view-talk" aria-pressed="false">Talk with Kai</button>
      <a href="/avatar/" id="view-character">Character only</a>
    </nav>
    <div id="stage">
      <div id="avatar3d" aria-hidden="true"></div>
      <div id="avatar-loading" role="status" aria-live="polite">
        Kai is getting ready…</div>
      <div class="room-info" aria-label="Room information">
        <div id="room-clock" hidden><time id="room-time"></time>
          <span id="room-date"></span><small id="room-zone"></small></div>
        <span id="room-connection" hidden data-state="unknown">Connection unknown</span>
      </div>
      <div class="scene-shortcut">
        <label for="quick-scene">Backdrop</label>
        <select id="quick-scene" aria-describedby="scene-switch-status" disabled>
          <option value="">Loading scenes…</option>
        </select>
        <span id="scene-switch-status" role="status" aria-live="polite"></span>
      </div>
      <div class="scene-caption">
    <div class="name">Kai</div>
    <div class="mood" id="mood">connecting</div>
    <div class="room-state">
      <div id="activity-status" aria-live="polite">Quietly here</div>
      <div id="camera-indicator">Camera off</div>
    </div>
    <div id="touch-feedback" role="status" aria-live="polite"></div>
    <div id="voice-state" role="status" aria-live="polite">
      Voice ready when you tap Listen</div>
      </div>
    </div>
    <button type="button" id="sync-adopt" hidden>Use current chat for draft</button>
    <div class="stage-controls" aria-label="Interact with Kai">
      <div class="control-group"><h2>Conversation</h2><div class="control-row">
        <button class="kai-button" type="button" id="chat-toggle" aria-expanded="false"
          aria-controls="conversation-panel"><span class="control-icon"
            aria-hidden="true">❝</span><span class="control-label">Talk</span></button>
        <button class="kai-button" type="button" id="quick-mic"><span
          class="control-icon" aria-hidden="true">◉</span>Listen</button>
      </div></div>
      <div class="control-group"><h2>A little affection</h2><div class="control-row">
        <button class="kai-button" type="button" data-touch="pat"><span
          class="control-icon" aria-hidden="true">♡</span>Pet</button>
        <button class="kai-button" type="button" data-touch="feed"><span
          class="control-icon" aria-hidden="true">◒</span>Feed</button>
        <button class="kai-button" type="button" data-touch="hug"><span
          class="control-icon" aria-hidden="true">✦</span>Hug</button>
      </div></div>
      <div class="control-group"><h2>Time together</h2><div class="control-row">
        <button class="kai-button" type="button" id="activity-toggle"><span
          class="control-icon" aria-hidden="true">✧</span><span
            class="control-label">Join me</span></button>
        <button class="kai-button" type="button" id="activity-end" hidden>End
          activity</button>
        <button class="kai-button" type="button" id="quiet-toggle"
          aria-pressed="false"><span class="control-icon"
            aria-hidden="true">☾</span><span class="control-label">Quiet
              mode</span></button>
      </div></div>
    </div>
    <div class="followup-card" id="followup-card" hidden aria-live="polite">
      <strong id="followup-topic"></strong>
      <p id="followup-reason"></p>
      <p id="followup-opener"></p>
      <div class="followup-actions">
        <button type="button" data-followup-choice="talk">Talk now</button>
        <button type="button" data-followup-choice="together">Do it together</button>
        <button type="button" data-followup-choice="snooze">Snooze</button>
        <button type="button" data-followup-choice="dismiss">Dismiss</button>
        <button type="button" data-followup-choice="disable">Don't bring this up
          again</button>
      </div>
    </div>
  </section>

  <section class="glass talk" id="conversation-panel"
    aria-label="Conversation with Kai">
    <header class="talk-head"><div class="conversation-title">
      <span class="kai-kicker">Your story</span>
      <h2>Conversation</h2>
      <p id="conversation-status" role="status" aria-live="polite" data-state="ready">
        Connecting to today's conversation…</p></div>
      <div><button class="kai-button" type="button" id="layout-open"
        aria-label="Choose conversation layout">View</button>
      <button class="kai-button" type="button" id="chat-close"
        aria-label="Close conversation">Close</button></div></header>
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
      <button id="new-chat" type="button"
        title="Start a separate conversation">New chat</button>
      <button id="chat-list-toggle" type="button" aria-expanded="false"
        aria-controls="chat-list"
          title="Return to an earlier conversation">Chats</button>
      <button id="send" type="submit">Send</button>
      <button id="deep-think" type="submit" disabled
        title="Checking Gaming PC availability">Deep Think</button>
      <span id="deep-think-reason" role="status">Checking Gaming PC…</span>
    </form>
    <div id="chat-list" hidden aria-label="Earlier conversations"></div>
  </section>
</div>
<aside class="glass settings-panel" id="settings-panel" hidden
  aria-label="Kai settings">
  <header><div><span class="kai-kicker">The room menu</span><h2>Settings</h2></div>
    <button class="kai-button" type="button" id="settings-close">Close</button></header>
  <nav class="settings-nav" role="tablist" aria-label="Settings categories">
    <button type="button" role="tab" id="settings-tab-look"
      aria-controls="settings-look"
      aria-selected="false" tabindex="-1">Look</button>
    <button type="button" role="tab" id="settings-tab-voice"
      aria-controls="settings-voice"
      aria-selected="true" tabindex="0">Voice &amp; view</button>
    <button type="button" role="tab" id="settings-tab-room"
      aria-controls="settings-room"
      aria-selected="false" tabindex="-1">Room</button>
    <button type="button" role="tab" id="settings-tab-kai" aria-controls="settings-kai"
      aria-selected="false" tabindex="-1">Kai</button>
    <button type="button" role="tab" id="settings-tab-check"
      aria-controls="settings-check" aria-selected="false"
      tabindex="-1">UI check</button>
  </nav>
  <div class="settings-section" id="settings-look" role="tabpanel"
    aria-labelledby="settings-tab-look" hidden><h3>Wardrobe &amp; movement</h3>
    <div id="wardrobe-dock" aria-label="Wardrobe controls"></div>
  </div>
  <div class="settings-section" id="settings-voice" role="tabpanel"
    aria-labelledby="settings-tab-voice"><h3>Voice &amp; view</h3>
  <label>Speaking rate
    <select id="voice-rate" aria-label="Kai speaking rate">
      <option value="0.85">0.85×</option><option value="1">1×</option>
      <option value="1.25">1.25×</option><option value="1.5">1.5×</option>
    </select>
  </label>
  <label>This browser is
    <select id="device-id" aria-label="This browser's device">
      <option value="unknown">Unspecified</option>
      <option value="venus">Venus</option>
      <option value="gaming-pc">Gaming PC</option>
    </select>
  </label>
  <label>Chat layout
    <select id="layout-mode" aria-label="Chat layout">
      <option value="auto">Follow screen</option>
      <option value="horizontal">Side by side</option>
      <option value="vertical">Stacked</option>
    </select>
  </label>
  <div class="links">
    <a href="/diary">Diary</a>
    <a href="#" id="framing">Full body</a>
    <a href="/avatar/" id="layout-switch">Character only</a>
  </div></div>
  <div class="settings-section" id="settings-room" role="tabpanel"
    aria-labelledby="settings-tab-room" hidden><h3>Awareness &amp; privacy</h3>
  <label><span>Show date &amp; time</span>
    <input id="room-clock-enabled" type="checkbox" checked></label>
  <label>Time zone <input id="room-timezone" type="text"
    aria-describedby="room-info-note"
    placeholder="America/Los_Angeles" spellcheck="false"></label>
  <p id="room-info-note" role="status"></p>
  <label><span>Show connection</span>
    <input id="room-connection-enabled" type="checkbox"></label>
  <label>Camera observation <select id="camera-mode">
    <option value="disabled">Off</option><option value="paused">Paused</option>
    <option value="enabled">On</option>
  </select></label>
  <label>Correct presence for this session
    <select id="presence-correction">
      <option value="auto">Use available signals</option>
      <option value="present">I'm here</option>
      <option value="absent">I'm away</option>
    </select>
  </label>
  <p id="camera-note">Camera status unavailable.</p>
  <div id="presence-status">Presence: unknown</div>
  <div id="sync-status">History: connecting</div>
  <div class="tiles">
    <span class="tile" id="t-nodes">nodes <b>-</b></span>
    <a class="tile" id="t-checks" href="/console">checks <b>-</b></a>
    <span class="tile" id="t-memories">memories <b>-</b></span>
    <span class="tile" id="t-model">model <b>-</b></span>
  </div><p id="status-checked">System readings have not arrived.</p>
  <details class="memory-review" id="memory-review">
    <summary>Review saved memories</summary>
    <label class="lets"><input type="checkbox" id="memory-pause">
      <span>Pause saved context in this browser</span></label>
    <p>This stops saved memories from informing chat replies here. Today's chat
      still continues, and follow-ups have separate controls. This choice stays
      on this browser after refresh.</p>
    <label class="lets"><input type="checkbox" id="memory-learning" disabled>
      <span>Pause automatic learning across devices</span></label>
    <p>When paused, Kai will not turn conversations into new long-term memories.
      Existing memories and chat history stay saved, and you can still add,
      correct, or forget a memory yourself. Load memories and enter the admin
      token to view or change this setting.</p>
    <p id="memory-learning-state" role="status" aria-live="polite">
      Automatic learning status has not been loaded.</p>
    <button type="button" id="memory-learning-save" disabled>
      Save learning setting</button>
    <p>Inspect, correct, forget, or export retained memories. Corrections become
      confirmed statements. Forgetting cannot be undone. The admin token is
      required for this private view and is cleared when Settings closes.</p>
    <label for="memory-token">Admin token</label>
    <input id="memory-token" type="password" autocomplete="off"
      spellcheck="false" aria-describedby="memory-status">
    <div class="memory-actions">
      <button type="button" id="memory-load">Load memories</button>
      <button type="button" id="memory-export" disabled>Export JSON</button>
    </div>
    <p id="memory-status" role="status" aria-live="polite">
      Enter the admin token to review saved memories.</p>
    <div id="memory-list"></div>
  </details></div>
  <div class="settings-section" id="settings-kai" role="tabpanel"
    aria-labelledby="settings-tab-kai" hidden><h3>Follow-ups &amp; permissions</h3>
  <div class="lets-row">
      <label class="lets"><input type="checkbox" id="followups-enabled">
        <span>Let Kai offer follow-ups</span></label>
      <label class="lets">I'm
        <select id="followup-activity" aria-label="Follow-up availability">
          <option value="available">available</option>
          <option value="gaming">gaming</option>
          <option value="editing">editing</option>
          <option value="studying">studying</option>
          <option value="call">on a call</option>
        </select>
      </label>
      <label class="lets">Kai's initiative
        <select id="followup-initiative" aria-label="Kai initiative">
          <option value="quiet">Quiet presence</option>
          <option value="visual">Visual offers</option>
          <option value="spoken">Spoken offers</option>
        </select>
      </label>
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
    <p>Kai notices direct “Remind me tomorrow to…” requests in conversation.
      Review or dismiss them here. You can also add one yourself.</p>
    <div id="followup-suggestion" class="followup-card" hidden>
      <strong>Possible follow-up from our conversation</strong>
      <p id="followup-suggestion-text"></p>
      <div class="followup-actions">
        <button type="button" id="suggestion-save">Set follow-up</button>
        <button type="button" id="suggestion-dismiss">Dismiss</button></div>
    </div>
    <details><summary>Add a specific reminder</summary><form id="followup-form">
      <input id="followup-text" placeholder="Something to revisit"
        aria-label="Follow-up topic">
      <input id="followup-when" type="datetime-local" aria-label="Follow-up time">
      <button type="submit">Remind me</button>
    </form></details>
    <details><summary>Review follow-ups and quiet hours</summary>
      <div class="followup-actions">
        <label>Quiet from <input id="followup-quiet-start" type="time"></label>
        <label>until <input id="followup-quiet-end" type="time"></label>
        <label>Hours between offers <input id="followup-min-hours" type="number"
          min="0" max="168" step="1"></label>
      </div>
      <div id="followup-list"></div>
    </details>
  </div>
  <div class="settings-section" id="settings-check" role="tabpanel"
    aria-labelledby="settings-tab-check" hidden>
    <h3>Guided UI check</h3>
    <p>Results stay in this browser only. No chat, camera, or microphone
      content is saved. Close this menu to try a step, then return to resume.</p>
    <div class="ui-check-card">
      <div id="ui-check-progress" role="status" aria-live="polite"></div>
      <h4 id="ui-check-title" tabindex="-1"></h4>
      <p id="ui-check-action"></p>
      <p><strong>Pass looks like:</strong> <span id="ui-check-expect"></span></p>
      <div class="ui-check-choices" role="group" aria-label="Result for this step">
        <button type="button" data-ui-check-result="pass">Pass</button>
        <button type="button" data-ui-check-result="issue">Issue found</button>
        <button type="button" data-ui-check-result="unavailable">Not available</button>
        <button type="button" data-ui-check-result="skip">Skip</button>
      </div>
      <label for="ui-check-note">Optional observation
        (stays here; never exported)</label>
      <textarea id="ui-check-note" maxlength="400"
        placeholder="Describe a visual issue. Do not enter private content."></textarea>
      <div id="ui-check-done-at"></div>
      <div class="ui-check-nav">
        <button type="button" id="ui-check-back">Back</button>
        <button type="button" id="ui-check-try">Close menu to try</button>
        <button type="button" id="ui-check-next">Next</button>
        <button type="button" id="ui-check-finish">Finish</button>
      </div>
      <div id="ui-check-finished" hidden>
        <h4>Check summary</h4>
        <pre id="ui-check-summary"></pre>
        <div class="ui-check-nav">
          <button type="button" id="ui-check-copy">Copy summary</button>
          <button type="button" id="ui-check-download">Download summary</button>
          <button type="button" id="ui-check-resume">Review steps</button>
        </div>
      </div>
      <p id="ui-check-message" role="status" aria-live="polite"></p>
    </div>
  </div>
</aside>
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

const shell = document.querySelector(".shell");
const layoutMode = document.getElementById("layout-mode");
try { layoutMode.value = localStorage.getItem("kai.layout-mode") || "auto"; } catch
  (_) {}
function applyLayout() {
  shell.classList.toggle("layout-horizontal", layoutMode.value === "horizontal");
  shell.classList.toggle("layout-vertical", layoutMode.value === "vertical");
  try { localStorage.setItem("kai.layout-mode", layoutMode.value); } catch (_) {}
}
applyLayout();
layoutMode.addEventListener("change", applyLayout);
const settingsPanel = document.getElementById("settings-panel");
function syncSettingsSpace() {
  if (!settingsPanel.hidden) shell.style.setProperty("--settings-height",
    `${Math.ceil(settingsPanel.getBoundingClientRect().height)}px`);
}
if (window.ResizeObserver) new ResizeObserver(syncSettingsSpace).observe(settingsPanel);
const chatToggle = document.getElementById("chat-toggle");
let settingsOpener = document.getElementById("settings-open");
let settingsReturnToChat = false;
const settingsTabs = Array.from(
  document.querySelectorAll(".settings-nav [role='tab']"));
const settingsPanels = settingsTabs.map((tab) =>
  document.getElementById(tab.getAttribute("aria-controls")));
function selectSettingsTab(index, moveFocus = false) {
  const selected = ((index % settingsTabs.length) + settingsTabs.length)
    % settingsTabs.length;
  settingsTabs.forEach((tab, i) => {
    const active = i === selected;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
    settingsPanels[i].hidden = !active;
  });
  settingsPanel.classList.toggle("look-open",
    settingsPanels[selected].id === "settings-look");
  if (moveFocus) settingsTabs[selected].focus();
}
settingsTabs.forEach((tab, index) => {
  tab.addEventListener("click", () => selectSettingsTab(index));
  tab.addEventListener("keydown", (event) => {
    const next = event.key === "ArrowRight" || event.key === "ArrowDown" ? index + 1
      : event.key === "ArrowLeft" || event.key === "ArrowUp" ? index - 1
      : event.key === "Home" ? 0 : event.key === "End" ? settingsTabs.length - 1 : null;
    if (next === null) return;
    event.preventDefault(); selectSettingsTab(next, true);
  });
});
function setControlLabel(button, label) {
  const text = button.querySelector(".control-label");
  if (text) text.textContent = label;
  else button.textContent = label;
}
function showTouchFeedback(text, duration = 2800) {
  const feedback = document.getElementById("touch-feedback");
  clearTimeout(window.KaiTouchFeedbackTimer);
  feedback.textContent = text;
  if (duration > 0) window.KaiTouchFeedbackTimer = setTimeout(() => {
    feedback.textContent = "";
  }, duration);
}
function openChat(open) {
  shell.classList.toggle("chat-open", open);
  chatToggle.setAttribute("aria-expanded", String(open));
  setControlLabel(chatToggle, open ? "Hide chat" : "Talk");
  document.getElementById("view-room").setAttribute("aria-pressed", String(!open));
  document.getElementById("view-talk").setAttribute("aria-pressed", String(open));
  if (open) {
    document.getElementById("say").focus({preventScroll: true});
  }
}
document.getElementById("view-room").addEventListener("click", () => openChat(false));
document.getElementById("view-talk").addEventListener("click", () => openChat(true));
chatToggle.addEventListener("click", () =>
  openChat(!shell.classList.contains("chat-open")));
document.getElementById("chat-close").addEventListener("click", () => {
  openChat(false);
  chatToggle.focus();
});
document.getElementById("quick-mic").addEventListener("click", () => {
  openChat(true);
  document.getElementById("mic").click();
});
function showSettings(opener, focus) {
  settingsReturnToChat = shell.classList.contains("chat-open");
  if (settingsReturnToChat) openChat(false);
  settingsOpener = opener;
  settingsPanel.hidden = false;
  shell.classList.add("menu-open");
  syncSettingsSpace();
  document.getElementById("settings-open").setAttribute("aria-expanded", "true");
  document.getElementById("wardrobe-open").setAttribute("aria-expanded", "true");
  (focus || document.getElementById("settings-close")).focus();
}
function hideSettings() {
  clearMemoryReview();
  settingsPanel.hidden = true;
  shell.classList.remove("menu-open");
  shell.style.removeProperty("--settings-height");
  document.getElementById("settings-open").setAttribute("aria-expanded", "false");
  document.getElementById("wardrobe-open").setAttribute("aria-expanded", "false");
  if (settingsReturnToChat) openChat(true);
  settingsReturnToChat = false;
  settingsOpener.focus();
}
document.getElementById("settings-open").addEventListener("click",
  (event) => { selectSettingsTab(1); showSettings(event.currentTarget); });
document.getElementById("wardrobe-open").addEventListener("click", () => {
  selectSettingsTab(0);
  showSettings(document.getElementById("wardrobe-open"),
    document.querySelector("#wardrobe-dock .kai-hud header") ||
      document.getElementById("settings-tab-look"));
  const hud = document.querySelector("#wardrobe-dock .kai-hud");
  if (hud?.classList.contains("collapsed")) hud.querySelector("header")?.click();
});
document.getElementById("settings-close").addEventListener("click", hideSettings);
document.getElementById("layout-open").addEventListener("click", (event) => {
  selectSettingsTab(1);
  showSettings(event.currentTarget, layoutMode);
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  if (!settingsPanel.hidden) {
    hideSettings();
  } else if (shell.classList.contains("chat-open")) {
    openChat(false);
    chatToggle.focus();
  }
});
const rateControl = document.getElementById("voice-rate");
try { rateControl.value = localStorage.getItem("kai.voice-rate") || "1"; } catch (_) {}
if (!Array.from(rateControl.options).some((option) => option.value ===
  rateControl.value)) {
  rateControl.value = "1";
}
window.KaiVoiceRate = Number(rateControl.value);
rateControl.addEventListener("change", () => {
  window.KaiVoiceRate = Number(rateControl.value);
  try { localStorage.setItem("kai.voice-rate", rateControl.value); } catch (_) {}
});
const quietToggle = document.getElementById("quiet-toggle");
let quietMode = false;
try { quietMode = localStorage.getItem("kai.quiet-mode") === "on"; } catch (_) {}
function setQuiet(on) {
  quietMode = on;
  window.KaiQuietMode = on;
  window.dispatchEvent(new CustomEvent("kai-quiet-mode", {detail:{enabled:on}}));
  quietToggle.setAttribute("aria-pressed", String(on));
  setControlLabel(quietToggle, on ? "Resume sound" : "Quiet mode");
  if (on) voice.stop();
  try { localStorage.setItem("kai.quiet-mode", on ? "on" : "off"); } catch (_) {}
  if (on) showFollowup(null);
  else refreshFollowups();
  showTouchFeedback(on
    ? "Quiet mode on · Kai will stay silent until you resume sound"
    : "Sound resumed");
}
quietToggle.setAttribute("aria-pressed", String(quietMode));
window.KaiQuietMode = quietMode;
setControlLabel(quietToggle, quietMode ? "Resume sound" : "Quiet mode");
quietToggle.addEventListener("click", () => setQuiet(!quietMode));

let sharedActivity = "stopped";
const activityButton = document.getElementById("activity-toggle");
const activityEnd = document.getElementById("activity-end");
function updateActivity() {
  window.KaiRestingTogether = sharedActivity === "running";
  window.dispatchEvent(new CustomEvent("kai-rest-mode", {
    detail:{enabled:window.KaiRestingTogether},
  }));
  setControlLabel(activityButton, sharedActivity === "running" ? "Stop activity" :
    sharedActivity === "paused" ? "Resume together" : "Join me");
  activityButton.setAttribute("aria-pressed", String(sharedActivity === "running"));
  document.getElementById("activity-status").textContent =
    sharedActivity === "running" ? "Resting together · tap to stop" :
    sharedActivity === "paused" ? "Activity paused" : "Quietly here";
  activityEnd.hidden = sharedActivity === "stopped";
  showTouchFeedback(sharedActivity === "running"
    ? "Spending time together · tap Stop activity to end"
    : sharedActivity === "paused" ? "Activity paused · tap Resume together"
    : "Activity ended · Kai is standing naturally",
    sharedActivity === "stopped" ? 3200 : 0);
}
function toggleActivity() {
  sharedActivity = sharedActivity === "running" ? "paused" : "running";
  window.KaiBody?.act(sharedActivity === "running" ? "sit" : "stand");
  updateActivity();
}
activityButton.addEventListener("click", toggleActivity);
activityEnd.addEventListener("click", () => {
  sharedActivity = "stopped";
  window.KaiBody?.act("stand");
  updateActivity();
});
let lastTouchAt = Date.now();
let ambientResting = false;
// The existing body and idle gaze carry a tiny, nonverbal day rhythm. It is
// local presentation only: no memory, message, or remote motion is written.
setInterval(() => {
  if (!window.KaiBody || sharedActivity !== "stopped" ||
      currentActivity !== "idle" || document.hidden ||
      Date.now() - lastTouchAt < 90000) return;
  ambientResting = !ambientResting;
  window.KaiBody.act(ambientResting ? "sit" : "stand");
  document.getElementById("activity-status").textContent =
    ambientResting ? "Resting quietly" : "Looking around";
}, 120000);
document.querySelectorAll("[data-touch]").forEach((button) => {
  button.addEventListener("click", () => {
    lastTouchAt = Date.now();
    ambientResting = false;
    const action = button.dataset.touch;
    if (action === "pat") window.KaiBody?.pat();
    else window.KaiBody?.ask(action);
    showTouchFeedback({pat: "A gentle pet · momentary",
      feed: "A little treat · momentary",
      hug: "A warm hug · momentary"}[action] || "Interaction");
    button.classList.add("tapped");
    setTimeout(() => button.classList.remove("tapped"), 350);
  });
});

const cameraMode = document.getElementById("camera-mode");
const presenceCorrection = document.getElementById("presence-correction");
let presenceOverride = null;
try {
  const saved = JSON.parse(sessionStorage.getItem("kai.presence-correction") || "null");
  if (saved && Date.now() - saved.at < 30 * 60 * 1000 &&
      ["present", "absent"].includes(saved.value)) presenceOverride = saved;
} catch (_) {}
presenceCorrection.value = presenceOverride?.value || "auto";
presenceCorrection.addEventListener("change", () => {
  presenceOverride = presenceCorrection.value === "auto" ? null :
    { value: presenceCorrection.value, at: Date.now() };
  try { sessionStorage.setItem("kai.presence-correction",
    JSON.stringify(presenceOverride)); } catch (_) {}
  refreshCamera();
});
window.KaiWorkloadBusy = null;
async function refreshWorkload() {
  try {
    const response = await fetch("/vision/workload");
    if (!response.ok) throw new Error("unavailable");
    const status = await response.json();
    window.KaiWorkloadBusy = status.busy;
    if (status.busy === true) {
      document.getElementById("activity-status").textContent =
        `Gaming PC busy · ${status.app || "workload"}`;
      showFollowup(null);
    } else if (sharedActivity === "stopped") updateActivity();
  } catch (_) { window.KaiWorkloadBusy = null; }
}
refreshWorkload();
setInterval(refreshWorkload, 30000);
async function refreshCamera() {
  try {
    const response = await fetch("/vision/camera/live");
    if (!response.ok) throw new Error("unavailable");
    const status = await response.json();
    cameraMode.value = !status.enabled ? "disabled" :
      status.state === "paused" && status.reason === "paused by the user" ? "paused"
        : "enabled";
    document.getElementById("camera-note").textContent =
      `Camera ${status.state}: ${status.reason}` +
      (status.last_seen ? ` · last observation ${
        new Date(status.last_seen).toLocaleString()}` : "");
    document.getElementById("camera-indicator").textContent =
      status.camera_active ? "Camera active" : status.enabled ?
      `Camera ${status.state}` : "Camera off";
    if (presenceOverride && Date.now() - presenceOverride.at >= 30 * 60 * 1000) {
      presenceOverride = null;
      presenceCorrection.value = "auto";
    }
    window.KaiPresence = presenceOverride?.value || status.presence || "unknown";
    document.getElementById("presence-status").textContent = presenceOverride
      ? `Presence: ${presenceOverride.value} (your correction, 30 min)`
      : status.presence === "present" ? "Presence: possibly here (camera)"
      : status.presence === "absent" ? "Presence: no person seen"
      : "Presence: I'm not sure";
    window.KaiCameraState = status.state;
  } catch (_) {
    document.getElementById("camera-note").textContent = "Camera status unavailable.";
    document.getElementById("camera-indicator").textContent =
      "Camera status unavailable";
    window.KaiPresence = presenceOverride?.value || "unknown";
    document.getElementById("presence-status").textContent = presenceOverride
      ? `Presence: ${presenceOverride.value} (your correction, 30 min)`
      : "Presence: I'm not sure";
  }
}
cameraMode.addEventListener("change", async () => {
  const response = await fetch("/vision/camera/live", {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled: cameraMode.value !== "disabled",
      paused: cameraMode.value === "paused" }),
  }).catch(() => null);
  if (!response?.ok) cameraMode.value = "disabled";
  refreshCamera();
});
refreshCamera();
setInterval(refreshCamera, 30000);

// The face draws itself; this is everything else the frame is good for.
let currentActivity = "idle";
let feedConnected = null;
const mood = document.getElementById("mood");
window.onKaiState = (state) => {
  currentActivity = state.activity || "idle";
  const hue = MOOD_HUE[state.emotion] || MOOD_HUE.neutral;
  document.documentElement.style.setProperty("--mood", hue);
  const reportedMood = state.activity === "idle"
    ? (state.emotion || "neutral")
    : `${state.emotion || "neutral"} \\u00b7 ${state.activity}`;
  if (feedConnected !== false) mood.textContent = reportedMood;
};

// Connection health is not an emotion: never call a neutral/offline face
// "asleep", and do not leave an old mood displayed as if it were live.
window.onKaiLive = (yes) => {
  feedConnected = yes;
  window.dispatchEvent(new CustomEvent("kai-room-signal",
    { detail: { connected: yes } }));
  if (!yes) mood.textContent = "offline";
  else if (mood.textContent === "offline") mood.textContent = "syncing";
};

// -- the quiet tiles -------------------------------------------------------
function tile(id, value, tone) {
  const el = document.getElementById(id);
  el.querySelector("b").textContent = value;
  el.className = "tile" + (tone ? " " + tone : "");
}

let voiceReady = false;   // does this host have a voice? (`/status`)

function capabilityStatusText(status, checkedAt) {
  const chat = status.brain_available ? "Chat service reported available" :
    "Chat service unavailable";
  const voice = !status.voice_available ? "Voice unavailable" :
    status.voice_health?.degraded ? "Voice fallback active" : "Voice available";
  const memory = Number.isInteger(status.memories) ? "Saved memory inventory reported" :
    "Saved memory status unknown";
  const compute = Number.isInteger(status.nodes_present) &&
    Number.isInteger(status.nodes)
    ? `Compute inventory ${status.nodes_present}/${status.nodes} reported` :
      "Compute inventory unknown";
  return `${chat} · ${voice} · ${memory} · ${compute} · ` +
    `checked ${checkedAt}. Model availability is not a generation check; ` +
    "open Console for current device evidence.";
}

async function refreshStatus() {
  try {
    const response = await fetch("/status");
    if (!response.ok) throw new Error("status unavailable");
    const status = await response.json();
    const nodes = `${status.nodes_present}/${status.nodes}`;
    tile("t-nodes", nodes, status.nodes_present < status.nodes ? "warn" : "");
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
    if (!voiceReady && !recording)
      setVoiceState("unavailable",
        "Kai's voice playback is unavailable · text still works");
    else if (voiceReady && !recording && voiceState.dataset.state === "unavailable")
      setVoiceState("ready", "Voice ready when you tap Listen");
    // The owner's uncensored mode: offered only where the host names a model
    // for it. The first reply after switching waits while the model loads.
    document.getElementById("adult-row").hidden = !status.adult_available;
    document.getElementById("status-checked").textContent =
      capabilityStatusText(status, new Date().toLocaleTimeString());
  } catch (err) {
    tile("t-nodes", "unavailable", "bad");
    tile("t-memories", "unavailable", "bad");
    tile("t-model", "unreachable", "bad");
    if (!recording)
      setVoiceState("unavailable",
        "Voice service status unavailable · text still works");
    document.getElementById("status-checked").textContent =
      `Status unavailable · last attempt ${new Date().toLocaleTimeString()}`;
  }
}
refreshStatus();
setInterval(refreshStatus, 30000);

// Read evidence independently: /status can be slow while a model is offline.
async function refreshHealth() {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10000);
  try {
    const response = await fetch("/health", { signal: controller.signal });
    if (!response.ok) throw new Error("health unavailable");
    const health = await response.json();
    const state = health.checks_state || "unknown";
    const tone = ["failing", "unavailable"].includes(state) ? "bad" : "warn";
    const skipped = Number.isInteger(health.checks_skipped) && health.checks_skipped > 0
      ? health.checks_skipped : 0;
    tile("t-checks", state === "skipped" ? `${skipped || "some"} skipped` : state,
      state === "passing" ? "" : tone);
    if (typeof document !== "undefined") document.getElementById("t-checks").title =
      (health.checks_last_run
        ? `Checks last ran ${new Date(health.checks_last_run).toLocaleString()}`
        : "No recorded check run") +
      (state === "skipped" ?
        ". Skipped checks are not passing; open Console for the reason." :
        ". Open Console for check evidence.");
  } catch (_) {
    tile("t-checks", "unavailable", "bad");
    if (typeof document !== "undefined")
      document.getElementById("t-checks").title = "Health endpoint unavailable";
  } finally {
    clearTimeout(timeout);
  }
}
refreshHealth();
setInterval(refreshHealth, 30000);

// -- talking ---------------------------------------------------------------
// One persistent conversation for the local calendar day. Reloads reopen it;
// New chat deliberately starts another one.
const CHAT_ID_KEY = "kai.active-conversation";
const CHAT_DAY_KEY = "kai.active-conversation-day";
const log = document.getElementById("log");
let conversation = null;
let historyRevision = 0;
let syncReady = Promise.resolve();
let conversationBusy = false;
function localDay() {
  const d = new Date();
  return [d.getFullYear(), String(d.getMonth() + 1).padStart(2, "0"),
    String(d.getDate()).padStart(2, "0")].join("-");
}
function rememberConversation(id) {
  historyRevision++;
  conversation = Number(id);
  try {
    localStorage.setItem(CHAT_ID_KEY, String(conversation));
    localStorage.setItem(CHAT_DAY_KEY, localDay());
  } catch (_) {}
}
function emptyLog() {
  log.classList.add("empty-state");
  const p = document.createElement("p");
  p.className = "empty";
  p.textContent = "Say something to Kai.";
  const starters = document.createElement("div");
  starters.className = "conversation-starters";
  starters.setAttribute("role", "group");
  starters.setAttribute("aria-label", "Start with a suggestion");
  for (const prompt of ["How are you feeling?", "Help me plan today",
    "Let's take a break"]) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.chatStarter = prompt;
    button.textContent = prompt;
    starters.appendChild(button);
  }
  log.replaceChildren(p, starters);
}
emptyLog();
async function restoreConversation() {
  const revision = historyRevision;
  const day = localDay();
  try {
    const id = Number(localStorage.getItem(CHAT_ID_KEY));
    if (!Number.isSafeInteger(id) || id <= 0
        || localStorage.getItem(CHAT_DAY_KEY) !== day) {
      localStorage.removeItem(CHAT_ID_KEY);
      return;
    }
    conversation = id;
    const response = await fetch(`/memory/conversations/${id}/turns`, {
      credentials: "same-origin",
    });
    if (revision !== historyRevision || day !== localDay()) return;
    if (!response.ok) {
      // A temporary outage must not silently abandon a remembered conversation.
      if (response.status === 404) {
        conversation = null;
        localStorage.removeItem(CHAT_ID_KEY);
      }
      throw new Error(`history ${response.status}`);
    }
    const turns = await response.json();
    if (revision !== historyRevision || day !== localDay()) return;
    rememberConversation(id);
    log.replaceChildren();
    for (const turn of turns) {
      bubble(turn.role === "user" ? "you" : "kai", turn.content);
    }
    if (!turns.length) emptyLog();
    log.scrollTop = log.scrollHeight;
  } catch (_) {
    if (revision !== historyRevision) return;
    bubble("kai", "Chat history could not load. Reload to retry, or choose New chat.");
  }
}
const historyReady = restoreConversation();
async function conversationId() {
  await historyReady;
  await syncReady;
  if (conversation !== null) return conversation;
  const made = await fetch("/memory/conversations/active", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: "{}",
  });
  if (!made.ok) throw new Error("Could not start a conversation");
  rememberConversation((await made.json()).id);
  return conversation;
}

const say = document.getElementById("say");
log.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-chat-starter]");
  if (!button) return;
  say.value = button.dataset.chatStarter;
  say.dispatchEvent(new Event("input", { bubbles:true }));
  say.focus();
});
const send = document.getElementById("send");
// A persona switch, however it happened: send the next message to the fresh
// The browser label is user-selected; it never asserts which models are online.
const deepThinkButton = document.getElementById("deep-think");
const deepThinkReason = document.getElementById("deep-think-reason");
let deepThinkReady = false;
let deepThinkCheck = 0;
function deepThinkLabel(reason) {
  if (/not enabled/i.test(reason)) return "Deep Think is not enabled.";
  if (/not definitely idle|workload changed/i.test(reason))
    return "Gaming PC is busy or its activity is unknown.";
  if (/Vision is using|Vision claimed/i.test(reason))
    return "Gaming PC is busy with vision.";
  if (/not installed/i.test(reason))
    return "Deep Think model is unavailable on Gaming PC.";
  return "Gaming PC is unreachable or Deep Think is unavailable.";
}
async function refreshDeepThink() {
  const check = ++deepThinkCheck;
  deepThinkReady = false;
  deepThinkButton.disabled = true;
  try {
    const response = await fetch("/chat/deep-think/status",
      {credentials:"same-origin", cache:"no-store"});
    if (!response.ok) throw new Error("status unavailable");
    const status = await response.json();
    if (check !== deepThinkCheck) return false;
    deepThinkReady = status.ready === true;
    deepThinkReason.textContent = deepThinkReady
      ? "Gaming PC ready for Deep Think" : deepThinkLabel(status.reason || "");
  } catch (_) {
    if (check !== deepThinkCheck) return false;
    deepThinkReason.textContent =
      "Deep Think status unavailable. Try again when connected.";
  }
  deepThinkButton.disabled = !deepThinkReady || send.disabled;
  deepThinkButton.title = deepThinkReason.textContent;
  return deepThinkReady;
}
refreshDeepThink();
setInterval(refreshDeepThink, 15000);
window.addEventListener("online", refreshDeepThink);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refreshDeepThink();
});
const chatList = document.getElementById("chat-list");
const chatListToggle = document.getElementById("chat-list-toggle");
async function openChatList() {
  if (!chatList.hidden) {
    chatList.hidden = true;
    chatListToggle.setAttribute("aria-expanded", "false");
    return;
  }
  chatList.replaceChildren();
  const response = await fetch("/memory/conversations?limit=30",
    {credentials:"same-origin"});
  if (!response.ok) throw new Error("Chat list unavailable");
  const chats = await response.json();
  const heading = document.createElement("h3");
  heading.textContent = "Recent chats";
  chatList.append(heading);
  if (!chats.length) chatList.textContent = "No earlier chats yet.";
  for (const chat of chats) {
    const button = document.createElement("button");
    button.type = "button";
    const date = new Date(chat.started_at).toLocaleDateString(undefined,
      {month:"short", day:"numeric"});
    button.textContent = `${chat.id === conversation ? "Current · " : ""}` +
      `${chat.title || `Chat ${chat.id}`} · ${date} · ` +
      `${chat.turn_count} turns`;
    button.setAttribute("aria-current", String(chat.id === conversation));
    button.addEventListener("click", async () => {
      if (send.disabled || recording) return;
      try {
        await syncReady;
        const claimed = await fetch("/memory/conversations/active", {
          method:"POST", headers:{"Content-Type":"application/json"},
          body:JSON.stringify({new_chat:true, preferred_id:chat.id}),
        });
        if (!claimed.ok) throw new Error("Could not switch chats");
        await showServerConversation((await claimed.json()).id, true);
        pendingActiveId = null; syncAdopt.hidden = true;
        chatList.hidden = true;
        chatListToggle.setAttribute("aria-expanded", "false");
        chatListToggle.focus();
      } catch (_) { setSyncStatus("Could not switch chats · current draft kept"); }
    });
    chatList.append(button);
  }
  chatList.hidden = false;
  chatListToggle.setAttribute("aria-expanded", "true");
  chatList.querySelector("button")?.focus();
}
chatListToggle.addEventListener("click", () => {
  openChatList().catch(() => setSyncStatus("Chat list unavailable"));
});
const deviceControl = document.getElementById("device-id");
const DRAFT_KEY = "kai.chat-draft";
const UNCERTAIN_KEY = "kai.chat-uncertain";
let pendingActiveId = null;
const syncAdopt = document.getElementById("sync-adopt");
function setSyncConflict(id) {
  pendingActiveId = id;
  syncAdopt.hidden = false;
  setSyncStatus("Another device changed chats · draft kept");
}
try { say.value = sessionStorage.getItem(DRAFT_KEY) || ""; } catch (_) {}
say.addEventListener("input", () => {
  try { sessionStorage.setItem(DRAFT_KEY, say.value); } catch (_) {}
});
const hostName = location.hostname.toLowerCase();
const inferredDevice = hostName === "100.68.170.10" || hostName.includes("venus")
  ? "venus" : hostName === "10.10.10.2" || hostName.includes("gaming-pc")
  ? "gaming-pc" : "unknown";
try { deviceControl.value = localStorage.getItem("kai.device-id") || inferredDevice; }
catch (_) { deviceControl.value = inferredDevice; }
if (deviceControl.value === "unknown" && inferredDevice !== "unknown")
  deviceControl.value = inferredDevice;
if (!["unknown", "venus", "gaming-pc"].includes(deviceControl.value))
  deviceControl.value = "unknown";
deviceControl.addEventListener("change", () => {
  try { localStorage.setItem("kai.device-id", deviceControl.value); } catch (_) {}
});
function setSyncStatus(text) {
  const label = deviceControl.value === "unknown"
    ? "unlabeled browser" : deviceControl.value;
  const message = `${text} · this browser: ${label}`;
  document.getElementById("sync-status").textContent = message;
  const status = document.getElementById("conversation-status");
  if (!conversationBusy) {
    status.textContent = message;
    status.dataset.state = /offline|unavailable|unconfirmed|could not|kept/i.test(text)
      ? "warning" : "ready";
  }
}
function setConversationStatus(text, state = "ready") {
  const status = document.getElementById("conversation-status");
  status.textContent = text;
  status.dataset.state = state;
}
function friendlyChatError(error) {
  const detail = String(error?.message || "");
  if (/\\b401\\b|\\b403\\b|unauthorized/i.test(detail))
    return "Your sign-in needs refreshing. Reload Kai, then retry your saved message.";
  if (/\\b429\\b|rate.?limit|too many requests/i.test(detail))
    return "Kai is busy right now. Your message is saved; try again shortly.";
  if (/failed to fetch|networkerror|fetch failed|connection refused|\\b5\\d\\d\\b/i
      .test(detail))
    return "Kai's reply service could not be reached. Your message is saved.";
  return detail || "Kai could not finish this reply. Your message is saved.";
}
function markTurn(node, turn) {
  if (turn.device_id && turn.role === "user") {
    node.title = `Sent from ${turn.device_id}`;
  }
}
async function showServerConversation(id, force = false) {
  const revision = historyRevision;
  const draft = say.value;
  const response = await fetch(`/memory/conversations/${id}/turns`);
  if (!response.ok) throw new Error("history unavailable");
  const turns = await response.json();
  if (!force && (send.disabled || say.value !== draft ||
      revision !== historyRevision)) return;
  historyRevision++;
  rememberConversation(id);
  log.replaceChildren();
  for (const turn of turns) {
    markTurn(bubble(turn.role === "user" ? "you" : "kai", turn.content), turn);
  }
  if (!turns.length) emptyLog();
  setSyncStatus(`History synced · conversation ${id}`);
}
syncReady = historyReady.then(async () => {
  const response = await fetch("/memory/conversations/active", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ preferred_id: conversation }),
  });
  if (!response.ok) throw new Error("sync unavailable");
  const active = await response.json();
  if (!say.value.trim()) await showServerConversation(active.id);
  else if (conversation && active.id !== conversation) setSyncConflict(active.id);
  else {
    if (!conversation) rememberConversation(active.id);
    setSyncStatus("History online · draft kept");
  }
}).catch(() => setSyncStatus("History offline · draft stays here"));
document.getElementById("new-chat").addEventListener("click", () => {
  if (send.disabled || recording) return;
  syncReady = syncReady.then(async () => {
    const response = await fetch("/memory/conversations/active", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ new_chat: true }),
    });
    if (!response.ok) throw new Error("new chat unavailable");
    pendingActiveId = null;
    syncAdopt.hidden = true;
    say.value = "";
    clearUncertainDelivery();
    failedDisplay = null;
    try {
      sessionStorage.removeItem(DRAFT_KEY);
    } catch (_) {}
    historyRevision++;
    rememberConversation((await response.json()).id);
    voice.stop();
    emptyLog();
    say.focus();
    setSyncStatus(`History synced · conversation ${conversation}`);
  }).catch(() => setSyncStatus("New chat unavailable · current chat kept"));
});
syncAdopt.addEventListener("click", async () => {
  if (!pendingActiveId || send.disabled) return;
  try {
    if (uncertainPrompt && conversation) {
      if (await checkUncertainDelivery(uncertainPrompt)) {
        if (say.value.trim() === uncertainPrompt) {
          say.value = "";
          sessionStorage.removeItem(DRAFT_KEY);
        }
        clearUncertainDelivery();
      } else clearUncertainDelivery();
    }
    await showServerConversation(pendingActiveId, true);
    pendingActiveId = null;
    syncAdopt.hidden = true;
  } catch (_) { setSyncStatus("History offline · draft stays here"); }
});
async function adoptSharedConversation(id) {
  const response = await fetch("/memory/conversations/active", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ new_chat: true, preferred_id: id }),
  });
  if (response.ok) setSyncStatus(`History synced · conversation ${id}`);
}
async function refreshSharedConversation() {
  if (send.disabled || recording || document.hidden) return;
  try {
    const response = await fetch("/memory/conversations/active");
    if (!response.ok) throw new Error("offline");
    const active = await response.json();
    if (!active || active.id === conversation) {
      pendingActiveId = null;
      syncAdopt.hidden = true;
      setSyncStatus(`History synced · conversation ${conversation || "new"}`);
      return;
    }
    if (say.value.trim()) {
      setSyncConflict(active.id);
      return;
    }
    pendingActiveId = null;
    syncAdopt.hidden = true;
    await showServerConversation(active.id);
  } catch (_) { setSyncStatus("History offline · draft stays here"); }
}
setInterval(refreshSharedConversation, 20000);
window.addEventListener("online", refreshSharedConversation);

// A persona switch adopts its fresh conversation for the other signed-in browsers.
// conversation it opened, and mark the change in the log. The body follows
// through the avatar (window.KaiPersonas); the greeting arrives as the reply.
function followPersona(swap, before) {
  rememberConversation(swap.conversation_id);
  adoptSharedConversation(swap.conversation_id);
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
const quickScene = document.getElementById("quick-scene");
const sceneSwitchStatus = document.getElementById("scene-switch-status");
let cozyAssetState = null;
const sceneNames = {plain:"Soft studio", room:"Room", cozy:"Cozy room",
  night:"Night sky", sunset:"Sunset", sakura:"Cherry blossoms",
  seaside:"Seaside", library:"Library", auto:"Match the time"};
window.addEventListener("kai-canvas-ready", () => {
  if (!window.KaiCanvas) return;
  quickScene.replaceChildren(...window.KaiCanvas.scenes.map((name) =>
    new Option(sceneNames[name] || name, name)));
  quickScene.value = window.KaiCanvas.scene;
  quickScene.disabled = false;
  sceneSwitchStatus.textContent = "Choose a place for Kai";
});
window.addEventListener("kai-canvas-unavailable", () => {
  quickScene.disabled = true;
  quickScene.replaceChildren(new Option("Scenes unavailable", ""));
  sceneSwitchStatus.textContent = "Scene controls are unavailable";
});
window.addEventListener("kai-scene", (event) => {
  quickScene.value = event.detail.scene;
  stage.classList.toggle("has-scene", event.detail.scene !== "plain");
  if (event.detail.scene === "cozy" && !event.detail.failed) {
    if (event.detail.pending) cozyAssetState = null;
    sceneSwitchStatus.textContent = cozyAssetState === "ready" ? "Cozy room ready"
      : cozyAssetState === "fallback" ? "Cozy room unavailable; using Room"
      : "Loading cozy room…";
    return;
  }
  sceneSwitchStatus.textContent = event.detail.failed ?
    "Scene unavailable; previous scene restored" :
    event.detail.pending ?
    `Changing to ${sceneNames[event.detail.scene] || event.detail.scene}…` :
    `${sceneNames[event.detail.scene] || event.detail.scene} ready`;
});
window.addEventListener("kai-room-asset", (event) => {
  cozyAssetState = event.detail.state;
  if (quickScene.value === "cozy") sceneSwitchStatus.textContent =
    cozyAssetState === "ready" ? "Cozy room ready" :
    "Cozy room unavailable; using Room";
});
quickScene.addEventListener("change", async () => {
  if (!window.KaiCanvas) return;
  quickScene.disabled = true;
  try { await window.KaiCanvas.setScene(quickScene.value); }
  finally { quickScene.disabled = false; }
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
    if (line.conversation_id) rememberConversation(line.conversation_id);
    bubble("kai", line.text);
    voice.say(line.text);
  } catch (_) { /* a missed line is not worth an error on the page */ }
});

function bubble(cls, text) {
  log.classList.remove("empty-state");
  const empty = log.querySelector(".empty");
  if (empty) empty.remove();
  log.querySelector(".conversation-starters")?.remove();
  const node = document.createElement("div");
  node.className = "msg " + cls;
  node.textContent = text;
  log.appendChild(node);
  log.scrollTop = log.scrollHeight;
  return node;
}
function savedSource(source) {
  if (/^conversation:\\d+$/.test(source || ""))
    return `Conversation ${source.split(":")[1]}`;
  if ((source || "").startsWith("user:correction:")) return "Your correction";
  if (source === "api") return "Saved directly";
  return "Saved source";
}
const mutedMemoryPrompts = new Set();
function memoryPromptMuted(id) {
  const key = `kai.memory-prompt-muted:${id}`;
  try { return sessionStorage.getItem(key) === "1"; }
  catch (_) { return mutedMemoryPrompts.has(id); }
}
function muteMemoryPrompt(id) {
  mutedMemoryPrompts.add(id);
  try { sessionStorage.setItem(`kai.memory-prompt-muted:${id}`, "1"); }
  catch (_) {}
}
function resolveMemoryPrompt(id) {
  muteMemoryPrompt(id);
  document.querySelectorAll(`.memory-checkin[data-memory-id="${id}"]`)
    .forEach((prompt) => prompt.remove());
}
function showMemoryContext(answer, records) {
  if (!Array.isArray(records) || !records.length) return;
  const details = document.createElement("details");
  details.className = "memory-context";
  const summary = document.createElement("summary");
  summary.textContent = `Saved context supplied (${records.length})`;
  details.appendChild(summary);
  const explanation = document.createElement("p");
  explanation.textContent = "Kai received these saved items for this reply. " +
    "They may not have influenced her answer.";
  details.appendChild(explanation);
  const list = document.createElement("ul");
  for (const record of records) {
    const item = document.createElement("li");
    const date = record.created_at
      ? new Date(record.created_at).toLocaleDateString() : "";
    const label = [record.kind, record.origin, savedSource(record.source), date]
      .filter(Boolean).join(" · ");
    item.textContent = `${label}: ${record.content || ""}`;
    list.appendChild(item);
  }
  details.appendChild(list);
  const tentative = records.find((record) =>
    record.origin === "inferred" && !record.confirmed_at &&
    Number.isSafeInteger(Number(record.id)) && Number(record.id) > 0);
  if (tentative && !memoryPromptMuted(tentative.id)) {
    const checkin = document.createElement("section");
    checkin.className = "memory-checkin";
    checkin.setAttribute("data-memory-id", String(tentative.id));
    checkin.setAttribute("role", "status");
    const message = document.createElement("p");
    message.textContent =
      "I received a tentative note for this reply. Want to review or correct it?";
    const actions = document.createElement("div");
    actions.className = "memory-checkin-actions";
    const review = document.createElement("button");
    review.type = "button";
    review.textContent = "Review note";
    review.setAttribute("aria-label", "Review tentative memory in Settings");
    review.addEventListener("click", (event) => {
      pendingMemoryReviewId = Number(tentative.id);
      selectSettingsTab(2);
      showSettings(event.currentTarget);
      memoryReview.open = true;
      memoryStatus.textContent =
        "Enter the admin token and load memories to review this tentative item.";
      memoryToken.focus({preventScroll: true});
    });
    const later = document.createElement("button");
    later.type = "button";
    later.textContent = "Later";
    later.addEventListener("click", () => {
      resolveMemoryPrompt(tentative.id);
    });
    actions.append(review, later);
    checkin.append(message, actions);
    answer.appendChild(checkin);
  }
  answer.appendChild(details);
}
const memoryReview = document.getElementById("memory-review");
let pendingMemoryReviewId = null;
const memoryPause = document.getElementById("memory-pause");
try { memoryPause.checked = localStorage.getItem("kai.memory-pause") === "on"; }
catch (_) {}
memoryPause.addEventListener("change", () => {
  try { localStorage.setItem("kai.memory-pause", memoryPause.checked ? "on" : "off"); }
  catch (_) {}
});
const memoryToken = document.getElementById("memory-token");
const memoryStatus = document.getElementById("memory-status");
const memoryList = document.getElementById("memory-list");
const memoryExport = document.getElementById("memory-export");
const memoryLearning = document.getElementById("memory-learning");
const memoryLearningSave = document.getElementById("memory-learning-save");
const memoryLearningState = document.getElementById("memory-learning-state");
function renderAutomaticLearningState(setting) {
  if (!setting.configured) {
    memoryLearningState.textContent =
      "Automatic distillation is disabled by Kai's service configuration.";
  } else if (!setting.enabled) {
    memoryLearningState.textContent = "Automatic learning is paused across devices.";
  } else {
    memoryLearningState.textContent = "Automatic learning is active across devices.";
  }
}
let reviewedMemories = null;
let memoryReviewEpoch = 0;
function clearMemoryReview() {
  memoryReviewEpoch++;
  memoryToken.value = "";
  reviewedMemories = null;
  memoryList.replaceChildren();
  memoryExport.disabled = true;
  memoryLearning.checked = false;
  memoryLearning.disabled = true;
  memoryLearningSave.disabled = true;
  memoryStatus.textContent = "Enter the admin token to review saved memories.";
}
memoryReview.addEventListener("toggle", () => {
  if (!memoryReview.open) clearMemoryReview();
});
function memoryHeaders() {
  const token = memoryToken.value.trim();
  if (!token) throw new Error("Enter the admin token first.");
  return {Authorization: `Bearer ${token}`};
}
async function memoryRequest(path, options = {}) {
  const headers = {...memoryHeaders(), ...options.headers};
  let response;
  try {
    response = await fetch(path, {
      ...options, headers,
    });
  } catch (_) { throw new Error("Memory storage or connection is unavailable."); }
  if (response.status === 401 || response.status === 403)
    throw new Error("That admin token was not accepted.");
  if (!response.ok) throw new Error(`Memory service unavailable (${response.status}).`);
  return response;
}
function renderMemoryReview(records) {
  memoryList.replaceChildren();
  for (const record of records) {
    const item = document.createElement("section");
    item.className = "memory-item";
    item.dataset.memoryId = String(record.id);
    const title = document.createElement("h4");
    title.textContent = `${record.kind} · ${record.origin}`;
    item.appendChild(title);
    const content = document.createElement("p");
    content.textContent = record.content;
    item.appendChild(content);
    const source = document.createElement("small");
    source.textContent = `${savedSource(record.source)} · ${
      new Date(record.created_at).toLocaleDateString()} · ${
      record.evidence || 1} source(s): ${
      (record.sources || []).map(savedSource).join(", ")}`;
    item.appendChild(source);
    const actions = document.createElement("div");
    actions.className = "memory-actions";
    const edit = document.createElement("button");
    edit.type = "button";
    edit.textContent = "Correct";
    edit.setAttribute("aria-label", `Correct memory ${record.id}`);
    const forget = document.createElement("button");
    forget.type = "button";
    forget.textContent = "Forget";
    forget.setAttribute("aria-label", `Forget memory ${record.id}`);
    if (record.origin === "inferred" && !record.confirmed_at) {
      const agree = document.createElement("button");
      agree.type = "button";
      agree.textContent = "Yes, remember this";
      agree.setAttribute("aria-label", `Confirm memory ${record.id}`);
      agree.addEventListener("click", async () => {
        agree.disabled = true;
        try {
          await memoryRequest(`/memory/${record.id}/confirm`, {method:"POST"});
          resolveMemoryPrompt(record.id);
          await loadMemoryReview("Memory confirmed across devices.");
        } catch (error) { memoryStatus.textContent = error.message; }
        finally { agree.disabled = false; }
      });
      actions.appendChild(agree);
    }
    actions.append(edit, forget);
    item.appendChild(actions);
    if (record.confirmed_at && ["fact", "preference"].includes(record.kind)) {
      const plan = document.createElement("button");
      plan.type = "button";
      plan.textContent = "Plan a check-in";
      plan.setAttribute("aria-label", `Plan check-in from memory ${record.id}`);
      actions.appendChild(plan);
      const form = document.createElement("form");
      form.className = "memory-checkin-form";
      form.hidden = true;
      const intro = document.createElement("p");
      intro.textContent = "Review the time and wording. Kai will only offer " +
        "this when follow-ups are enabled and you're available.";
      form.appendChild(intro);
      function field(labelText, type, value, maxLength) {
        const label = document.createElement("label");
        label.textContent = labelText;
        const input = document.createElement("input");
        input.type = type;
        input.required = true;
        if (maxLength) input.maxLength = maxLength;
        input.value = value;
        label.appendChild(input);
        form.appendChild(label);
        return input;
      }
      const topic = field("Topic", "text",
        (record.subject || record.content).slice(0, 160), 160);
      const tomorrow = new Date();
      tomorrow.setDate(tomorrow.getDate() + 1);
      tomorrow.setHours(9, 0, 0, 0);
      const when = field("Check-in time", "datetime-local",
        `${tomorrow.getFullYear()}-${String(tomorrow.getMonth()+1).padStart(2,"0")}-${String(tomorrow.getDate()).padStart(2,"0")}T09:00`);
      const opener = field("What Kai will say", "text",
        "Would you like to talk about this now?", 400);
      const schedule = document.createElement("button");
      schedule.type = "submit";
      schedule.textContent = "Schedule check-in";
      const cancel = document.createElement("button");
      cancel.type = "button";
      cancel.textContent = "Cancel";
      cancel.addEventListener("click", () => { form.hidden = true; plan.focus(); });
      form.append(schedule, cancel);
      plan.addEventListener("click", () => {
        form.hidden = !form.hidden;
        if (!form.hidden) topic.focus();
      });
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const due = new Date(when.value);
        if (!Number.isFinite(due.getTime()) || due <= new Date()) {
          memoryStatus.textContent = "Choose a future check-in time.";
          return;
        }
        schedule.disabled = true;
        try {
          await memoryRequest("/followups", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body:JSON.stringify({topic:topic.value.trim(),
              reason:"You confirmed this saved note and approved a check-in",
              opener:opener.value.trim(), due_at:due.toISOString(),
              memory_id:record.id}),
          });
          form.hidden = true;
          memoryStatus.textContent = "Check-in scheduled. You can review or " +
            "disable it under Follow-ups.";
          refreshFollowups();
        } catch (error) { memoryStatus.textContent = error.message; }
        finally { schedule.disabled = false; }
      });
      item.appendChild(form);
    }
    const editor = document.createElement("textarea");
    editor.className = "memory-edit";
    editor.setAttribute("aria-label", `Correct memory ${record.id}`);
    editor.maxLength = 10000;
    editor.value = record.content;
    editor.hidden = true;
    const save = document.createElement("button");
    save.type = "button";
    save.textContent = "Save correction";
    save.hidden = true;
    edit.addEventListener("click", () => {
      editor.hidden = !editor.hidden;
      save.hidden = editor.hidden;
      if (!editor.hidden) editor.focus();
    });
    save.addEventListener("click", async () => {
      const content = editor.value.trim();
      if (content.length < 3) {
        memoryStatus.textContent = "A correction needs at least three characters.";
        return;
      }
      save.disabled = true;
      try {
        await memoryRequest(`/memory/${record.id}`, {
          method:"PUT", headers:{"Content-Type":"application/json"},
          body:JSON.stringify({content}),
        });
        resolveMemoryPrompt(record.id);
        await loadMemoryReview("Correction saved across devices.");
      } catch (error) { memoryStatus.textContent = error.message; }
      finally { save.disabled = false; }
    });
    forget.addEventListener("click", async () => {
      if (!window.confirm(`Forget this ${record.kind} memory permanently?`)) return;
      forget.disabled = true;
      try {
        await memoryRequest(`/memory/${record.id}`, {method:"DELETE"});
        resolveMemoryPrompt(record.id);
        await loadMemoryReview("Memory forgotten across devices.");
      } catch (error) { memoryStatus.textContent = error.message; }
      finally { forget.disabled = false; }
    });
    item.append(editor, save);
    memoryList.appendChild(item);
  }
}
async function loadMemoryReview(message = "") {
  const epoch = ++memoryReviewEpoch;
  memoryStatus.textContent = "Loading saved memories…";
  let targetMessage = "";
  try {
    const [loaded, learning] = await Promise.all([
      memoryRequest("/memory/export").then(response => response.json()),
      memoryRequest("/memory/learning").then(response => response.json()),
    ]);
    if (epoch !== memoryReviewEpoch) return;
    reviewedMemories = loaded;
    memoryLearning.checked = !learning.enabled;
    renderAutomaticLearningState(learning);
    memoryLearning.disabled = false;
    memoryLearningSave.disabled = false;
    renderMemoryReview(reviewedMemories.memories || []);
    if (pendingMemoryReviewId !== null) {
      const target = memoryList.querySelector(
        `[data-memory-id="${pendingMemoryReviewId}"]`);
      if (target) {
        target.classList.add("memory-item-target");
        target.scrollIntoView({block:"nearest", behavior:"smooth"});
        targetMessage =
          "The tentative item from Kai's reply is highlighted below.";
      } else {
        targetMessage =
          "That item is no longer saved. The current memory list is shown below.";
      }
      pendingMemoryReviewId = null;
    }
    memoryExport.disabled = false;
    memoryStatus.textContent = message || targetMessage ||
      `${reviewedMemories.memories.length} saved memories loaded.`;
  } catch (error) {
    if (epoch !== memoryReviewEpoch) return;
    reviewedMemories = null;
    memoryList.replaceChildren();
    memoryExport.disabled = true;
    memoryLearning.disabled = true;
    memoryLearningSave.disabled = true;
    memoryStatus.textContent = error.message;
  }
}
memoryLearningSave.addEventListener("click", async () => {
  memoryLearningSave.disabled = true;
  try {
    const response = await memoryRequest("/memory/learning", {
      method:"PUT", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({enabled:!memoryLearning.checked}),
    });
    const saved = await response.json();
    memoryLearning.checked = !saved.enabled;
    renderAutomaticLearningState(saved);
    memoryStatus.textContent =
      "Learning preference saved. Existing memory is unchanged.";
  } catch (error) {
    memoryStatus.textContent = error.message;
  } finally {
    memoryLearningSave.disabled = false;
  }
});
document.getElementById("memory-load").addEventListener("click", () =>
  loadMemoryReview());
memoryExport.addEventListener("click", () => {
  if (!reviewedMemories) return;
  const blob = new Blob([JSON.stringify(reviewedMemories, null, 2)],
    {type:"application/json"});
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `kai-memories-${new Date().toISOString().slice(0,10)}.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

// The task clock owns due dates. This page only claims an eligible offer and
// displays the stored reason; a reload sees the same offer, never a duplicate.
const followupCard = document.getElementById("followup-card");
const followupEnabled = document.getElementById("followups-enabled");
const followupActivity = document.getElementById("followup-activity");
const followupInitiative = document.getElementById("followup-initiative");
let followupSettings = null;
let visibleFollowup = null;
const suggestionBox = document.getElementById("followup-suggestion");
let suggestion = null;
function renderSuggestion() {
  suggestionBox.hidden = !suggestion;
  if (suggestion) document.getElementById("followup-suggestion-text").textContent =
    `You mentioned revisiting ${suggestion.topic} tomorrow. ` +
    "Set a follow-up for 9:00 AM?";
}
function clearSuggestion() {
  suggestion = null;
  renderSuggestion();
}
function suggestFromConversation(text, sourceId) {
  // Suggest only from an explicit future-oriented statement; vague or
  // sensitive inferences must not become proactive topics on their own.
  const match = new RegExp(
    "^(?:let's|we should|can we) (?:revisit|check|follow up on) " +
    "(.+?) tomorrow[.!?]?$", "i").exec(text.trim());
  if (!match || !sourceId) return;
  const topic = match[1].trim();
  if (!topic || topic.length > 160) return;
  const due = new Date();
  due.setDate(due.getDate() + 1);
  due.setHours(9, 0, 0, 0);
  suggestion = { topic, due_at: due.toISOString(), conversation_id: sourceId };
  renderSuggestion();
  document.getElementById("touch-feedback").textContent =
    "Possible follow-up · review it in Settings";
}
renderSuggestion();
document.getElementById("new-chat").addEventListener("click", clearSuggestion);
document.getElementById("suggestion-dismiss").addEventListener(
  "click", clearSuggestion);
document.getElementById("suggestion-save").addEventListener("click", async () => {
  if (!suggestion) return;
  const row = suggestion;
  const response = await fetch("/followups", { method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...row,
      reason: "You suggested revisiting this in conversation",
      opener: `You mentioned revisiting ${row.topic}. Want to talk about it?` }),
  }).catch(() => null);
  if (!response?.ok) {
    document.getElementById("followup-suggestion-text").textContent =
      "Could not save this follow-up. Try again when Kai is connected.";
    return;
  }
  clearSuggestion();
  refreshFollowups();
  document.getElementById("touch-feedback").textContent = "Follow-up set for tomorrow";
});
function showFollowup(row) {
  visibleFollowup = row;
  followupCard.hidden = !row;
  if (!row) return;
  document.getElementById("followup-topic").textContent = row.topic;
  document.getElementById("followup-reason").textContent = "Why: " + row.reason;
  document.getElementById("followup-opener").textContent = row.opener;
  if (followupSettings?.initiative === "spoken" && !quietMode &&
      window.KaiPresence === "present" && window.KaiWorkloadBusy === false &&
      window.KaiSpeakOffer) {
    const key = "kai.spoken-followup-id";
    let prior = null;
    try { prior = localStorage.getItem(key); } catch (_) {}
    if (prior !== String(row.id)) {
      if (window.KaiSpeakOffer(row.opener)) {
        try { localStorage.setItem(key, String(row.id)); } catch (_) {}
      }
    }
  }
}
async function refreshFollowups() {
  try {
    const list = await (await fetch("/followups")).json();
    followupSettings = list.settings;
    followupEnabled.checked = Boolean(list.settings.enabled);
    followupActivity.value = list.settings.activity;
    followupInitiative.value = list.settings.initiative || "visual";
    document.getElementById("followup-quiet-start").value = list.settings.quiet_start;
    document.getElementById("followup-quiet-end").value = list.settings.quiet_end;
    document.getElementById("followup-min-hours").value = list.settings.min_hours;
    const review = document.getElementById("followup-list");
    review.replaceChildren();
    for (const item of list.followups) {
      const line = document.createElement("div");
      line.textContent = `${item.topic} · ${item.state} · ` +
        `${new Date(item.due_at).toLocaleString()} `;
      const clear = document.createElement("button");
      clear.type = "button";
      clear.textContent = "Clear";
      clear.addEventListener("click", async () => {
        const response = await fetch(`/followups/${item.id}`, { method: "DELETE" });
        if (response.ok) { if (visibleFollowup?.id === item.id) showFollowup(null);
          refreshFollowups(); }
      });
      line.appendChild(clear);
      review.appendChild(line);
    }
    if (!list.settings.enabled || quietMode || window.KaiWorkloadBusy === true ||
        document.hidden || currentActivity !== "idle"
        || send.disabled) {
      showFollowup(null);
      return;
    }
    const current = await (await fetch("/followups/current")).json();
    if (current) { showFollowup(current); return; }
    if (visibleFollowup) showFollowup(null);
    const response = await fetch("/followups/claim", { method: "POST" });
    if (response.ok) showFollowup(await response.json());
  } catch (_) { /* ordinary chat remains available */ }
}
followupEnabled.addEventListener("change", async () => {
  if (!followupSettings) return;
  try {
    const response = await fetch("/followups/settings", {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...followupSettings, enabled: followupEnabled.checked }),
    });
    if (!response.ok) throw new Error("settings failed");
    followupSettings = await response.json();
    if (!followupSettings.enabled) showFollowup(null);
    else refreshFollowups();
  } catch (_) { followupEnabled.checked = !followupEnabled.checked; }
});
followupActivity.addEventListener("change", async () => {
  if (!followupSettings) return;
  try {
    const response = await fetch("/followups/settings", {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...followupSettings, activity: followupActivity.value }),
    });
    if (!response.ok) throw new Error("settings failed");
    followupSettings = await response.json();
    if (followupSettings.activity !== "available") showFollowup(null);
    else refreshFollowups();
  } catch (_) { followupActivity.value = followupSettings.activity; }
});
followupInitiative.addEventListener("change", async () => {
  if (!followupSettings) return;
  const response = await fetch("/followups/settings", {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...followupSettings,
      initiative: followupInitiative.value }),
  }).catch(() => null);
  if (response?.ok) {
    followupSettings = await response.json();
    refreshFollowups();
  } else followupInitiative.value = followupSettings.initiative || "visual";
});
for (const id of ["followup-quiet-start", "followup-quiet-end", "followup-min-hours"]) {
  document.getElementById(id).addEventListener("change", async () => {
    if (!followupSettings) return;
    const start = document.getElementById("followup-quiet-start").value;
    const end = document.getElementById("followup-quiet-end").value;
    const hours = Number(document.getElementById("followup-min-hours").value);
    if (!start || !end || !Number.isFinite(hours)) return;
    const response = await fetch("/followups/settings", {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...followupSettings, quiet_start: start,
        quiet_end: end, min_hours: hours }),
    });
    if (response.ok) { followupSettings = await response.json(); refreshFollowups(); }
  });
}
document.querySelectorAll("[data-followup-choice]").forEach((button) => {
  button.addEventListener("click", async () => {
    if (!visibleFollowup) return;
    const choice = button.dataset.followupChoice;
    const response = await fetch(`/followups/${visibleFollowup.id}/choice`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ choice }),
    });
    if (!response.ok) return;
    const row = await response.json();
    showFollowup(null);
    if ((choice === "talk" || choice === "together") && row.conversation_id) {
      if (choice === "together" && sharedActivity !== "running") toggleActivity();
      openChat(true);
      historyRevision++;
      rememberConversation(row.conversation_id);
      adoptSharedConversation(row.conversation_id);
      log.replaceChildren();
      bubble("kai", row.opener);
      say.focus();
    }
  });
});
const followupForm = document.getElementById("followup-form");
const followupWhen = document.getElementById("followup-when");
const tomorrow = new Date();
tomorrow.setDate(tomorrow.getDate() + 1);
tomorrow.setHours(9, 0, 0, 0);
followupWhen.value = [tomorrow.getFullYear(), String(tomorrow.getMonth() +
  1).padStart(2,"0"),
  String(tomorrow.getDate()).padStart(2,"0")].join("-") + "T09:00";
followupForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const topic = document.getElementById("followup-text").value.trim();
  const due = new Date(followupWhen.value);
  if (!topic || !Number.isFinite(due.getTime())) return;
  const response = await fetch("/followups", { method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ topic, reason: "You asked Kai to revisit this",
      opener: `You asked me to remind you to ${topic}. Want to talk about it?`,
      due_at: due.toISOString() }),
  });
  if (response.ok) {
    document.getElementById("followup-text").value = "";
    bubble("kai", `I'll revisit ${topic} at ${due.toLocaleString()}.`);
  }
});
refreshFollowups();
setInterval(refreshFollowups, 60000);
document.addEventListener("visibilitychange", () => { if (!document.hidden)
  refreshFollowups(); });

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
const voiceState = document.getElementById("voice-state");
function setVoiceState(state, text) {
  voiceState.dataset.state = state;
  voiceState.textContent = text;
}
let recorder = null, chunks = [], recording = false, mediaStream = null;
let recordingEndedAt = null;
let vadCtx = null, vadRAF = null, hardCap = null, heardSpeech = false;

// Over plain HTTP `navigator.mediaDevices` is undefined; hide the button rather
// than offer one that cannot work.
if (!navigator.mediaDevices || !window.MediaRecorder) {
  mic.style.display = "none";
  document.getElementById("quick-mic").disabled = true;
  setVoiceState("unavailable", "Microphone unavailable in this browser or connection");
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
    setVoiceState("unavailable", "Microphone muted on Venus");
    bubble("kai", "Microphone input is muted on Venus.");
    return;
  }
  voice.stop();
  setVoiceState("permission", "Waiting for microphone permission…");
  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true },
    });
  } catch (err) {
    setVoiceState("unavailable", err?.name === "NotAllowedError"
      ? "Microphone permission denied · allow it in browser settings"
      : "Microphone unavailable · check the device and try again");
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
    setVoiceState("unavailable", "This browser cannot record audio");
    bubble("kai", "This browser can't record audio (" + (err.message || err) + ").");
    return;
  }
  recorder.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
  recorder.onstop = onRecorderStop;
  recorder.start(200);            // flush every 200ms so a short clip is never lost
  recording = true;
  setVoiceState("listening", "Listening · pause or tap to send");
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
  if (recording) recordingEndedAt = performance.now();
  if (recorder && recording && recorder.state !== "inactive") {
    try { recorder.stop(); } catch (_) { /* already stopping */ }
  }
  recording = false;
  if (recorder) setVoiceState("processing", "Processing your voice…");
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
      if (savedValue !== null && savedValue.trim() !== "") {
        savedSpeak = Number(savedValue);
      }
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
  if (!blob.size) {
    setVoiceState("ready", "No sound captured · tap Listen to retry");
    return;
  }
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
  if (send.disabled) return;
  send.disabled = true; mic.disabled = true;
  voice.beginTurn("voice", recordingEndedAt ?? performance.now());
  setVoiceState("processing", "Processing your voice…");
  await historyReady;
  const heard = bubble("you", "");
  heard.innerHTML =
    '<span class="dots"><span></span><span></span><span></span></span>';
  const answer = bubble("kai", "");
  answer.innerHTML =
    '<span class="dots"><span></span><span></span><span></span></span>';
  try {
    const chatStarted = performance.now();
    const ext = type === "audio/wav" ? "wav"
              : type.includes("mp4") ? "mp4"
              : type.includes("ogg") ? "ogg" : "webm";
    const form = new FormData();
    form.append("audio", blob, "voice." + ext);
    form.append("conversation_id", await conversationId());
    form.append("device_id", deviceControl.value);
    const hints = currentHints();
    for (const [key, value] of Object.entries(hints)) form.append(key, value);
    form.append("use_tools", document.getElementById("tools").checked);
    form.append("recall", !memoryPause.checked);
    const res = await fetch("/chat/voice", { method: "POST", body: form });
    if (res.status === 501) throw new Error("no-speech");
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();
    voice.heard(data, performance.now() - chatStarted);
    if (data.heard?.text) {
      scheduleConversationReminder(data.heard.text, data.conversation_id);
      suggestFromConversation(data.heard.text, data.conversation_id);
    }
    if (data.persona) followPersona(data.persona, answer);
    heard.textContent = (data.heard && data.heard.text) || "(couldn't make that out)";
    if (data.text) {
      answer.textContent = data.text;
      showMemoryContext(answer, data.memory_context);
      talkFor(data.text);
    }
    else {
      answer.remove(); voice.endTurn();
      setVoiceState("ready", "Ready to listen");
    }
  } catch (err) {
    setVoiceState("unavailable", err.message === "no-speech"
      ? "Voice service unavailable · text still works"
      : "Voice request failed · try again or type instead");
    voice.endTurn();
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
  return !quietMode && voiceReady && speakBox.checked && window.KaiAudioOutputEnabled
    !== false;
}

const voice = (() => {
  let ctx = null, analyser = null, timeBuf = null, freqBuf = null;
  let generation = 0, chain = Promise.resolve(), source = null, raf = null;
  let cancelBarrier = Promise.resolve(), pending = 0, turn = null;
  const requests = new Set();
  const samples = [];
  const clock = () => performance.now();
  const voiceStatus = (state, text) => {
    if (typeof setVoiceState === "function") setVoiceState(state, text);
  };
  function beginTurn(kind, endedAt = clock()) {
    turn = { kind, endedAt, firstPlaybackMs: null, finalPlaybackMs: null,
      synthesis: [], recognitionMs: null, modelGenerationMs: null,
      chatRoundTripMs: null, interruptionStopCallMs: null };
  }
  function heard(data, roundTripMs) {
    if (!turn) return;
    turn.chatRoundTripMs = roundTripMs;
    if (Number.isFinite(data.heard?.latency_s)) {
      turn.recognitionMs = data.heard.latency_s * 1000;
    }
    if (Number.isFinite(data.duration_s)) {
      turn.modelGenerationMs = data.duration_s * 1000;
    }
  }
  function exportTimings() {
    return samples.map((sample) => ({ ...sample,
      synthesis: sample.synthesis.map((item) => ({ ...item })) }));
  }
  // Local browser evidence only. Playback start/end are Web Audio scheduling
  // proxies; physical speaker latency and silence need a loopback measurement.
  window.KaiVoiceTimings = { export: exportTimings };
  function finishTurn() {
    if (!turn) return;
    samples.push(turn);
    if (samples.length > 100) samples.shift();
    turn = null;
  }
  function endTurn() {
    const measured = turn;
    chain.finally(() => { if (turn === measured) finishTurn(); });
  }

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
    if (!ctx || !speaking() || !/[\\p{L}\\p{N}]/u.test(text)) return false;
    const gen = generation;
    const measured = turn;
    const controller = new AbortController();
    requests.add(controller);
    pending++;
    // Fetched now, in parallel with whatever is playing; played in turn.
    const audio = cancelBarrier.then(() => {
      if (gen !== generation) return null;
      const started = clock();
      return fetch("/speech/say", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
      signal: controller.signal,
      }).then(async (r) => {
        if (!r.ok) return null;
        // Her voice just fell back (the server hands this out once, ever):
        // say why before the sentence that sounds different.
        const notice = r.headers.get("X-Kai-Voice-Notice");
        const bytes = await r.arrayBuffer();
        const serverMs = r.headers.get("X-Kai-Synthesis-Ms");
        if (measured) measured.synthesis.push({
          requestMs: clock() - started,
          serverMs: serverMs !== null && Number.isFinite(Number(serverMs))
            ? Number(serverMs) : null,
        });
        return { bytes, notice: notice ? fetchVoice(notice, controller.signal) : null };
      });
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
      if (notice && gen === generation) await play(notice, measured);
      if (gen === generation) await play(got.main, measured);
    }).finally(() => { pending--; });
    return true;
  }

  function fetchVoice(text, signal) {
    return fetch("/speech/say", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
      signal,
    })
      .then((r) => (r.ok ? r.arrayBuffer() : null))
      .then((b) => (b ? ctx.decodeAudioData(b) : null))
      .catch(() => null);
  }

  function play(buffer, measured) {
    return new Promise((resolve) => {
      const src = ctx.createBufferSource();
      src.buffer = buffer;
      if (src.playbackRate) src.playbackRate.value =
        [0.85, 1, 1.25, 1.5].includes(window.KaiVoiceRate) ? window.KaiVoiceRate : 1;
      src.connect(analyser);
      src.onended = () => {
        if (measured && measured.interruptionStopCallMs === null) {
          measured.finalPlaybackMs = clock() - measured.endedAt;
        }
        if (source === src) {
          source = null; mouth(null);
          voiceStatus("ready", "Ready to listen");
        }
        resolve();
      };
      source = src;
      src.start();
      voiceStatus("speaking", "Kai is speaking · tap Listen to interrupt");
      if (measured && measured.firstPlaybackMs === null) {
        measured.firstPlaybackMs = clock() - measured.endedAt;
      }
      if (!raf) raf = requestAnimationFrame(frame);
    });
  }

  // Barge-in: a new message or a mic tap silences her at once, and anything
  // still queued or in flight from the old reply is dropped by generation.
  function stop({ notify = true } = {}) {
    const active = pending > 0 || source !== null;
    const signalledAt = clock();
    const interrupted = turn;
    if (active && interrupted) interrupted.interruptionStopCallMs = 0;
    if (interrupted) finishTurn();
    generation++;
    chain = Promise.resolve();
    for (const request of requests) request.abort();
    requests.clear();
    if (source) { try { source.stop(); } catch (_) {} }
    if (active) voiceStatus("interrupted", "Interrupted · ready to listen");
    if (active && interrupted) {
      interrupted.interruptionStopCallMs = clock() - signalledAt;
    }
    mouth(null);
    // Wait for the server to acknowledge cancellation before sending the next
    // sentence. Otherwise a delayed cancel can kill the *new* turn's synthesis.
    if (notify && active) {
      window.dispatchEvent(new CustomEvent("kai-motion-cancel"));
      cancelBarrier = cancelBarrier.then(() =>
        fetch("/speech/cancel", { method: "POST" }))
        .catch(() => {});
    }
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

  return { unlock, say, stop, beginTurn, heard, endTurn };
})();
window.KaiSpeakOffer = (text) => voice.say(text);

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
    voice.endTurn();
    return;
  }
  voice.endTurn();
  startTalking();
  talkStop = setTimeout(stopTalking, Math.min(7000, 700 + (text || "").length * 45));
}

function currentHints() {
  const manual = followupActivity.value;
  return {
    presence_hint: window.KaiPresence || "unknown",
    presence_source: presenceOverride ? "manual" :
      window.KaiCameraState === "ready" ? "camera" : "unknown",
    activity_hint: manual !== "available" ? manual :
      window.KaiWorkloadBusy === true ? "busy" : "unknown",
  };
}

async function scheduleConversationReminder(text, sourceId) {
  const match = /^remind me tomorrow to (.+?)[.!?]?$/i.exec(text.trim());
  if (!match || !sourceId) return;
  const topic = match[1].trim();
  const due = new Date();
  due.setDate(due.getDate() + 1);
  due.setHours(9, 0, 0, 0);
  try {
    const saved = await fetch("/followups", { method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ topic, reason: "You asked Kai to remind you",
        opener: `You asked me to remind you to ${topic}. Want to talk about it?`,
        due_at: due.toISOString(), conversation_id: sourceId }),
    });
    if (saved.ok) bubble("kai", `Reminder set for ${due.toLocaleString()}. ` +
      (followupEnabled.checked ? "I'll offer it when you're available." :
        "Turn on follow-ups in Settings for an interactive prompt."));
  } catch (_) { /* chat and voice keep working; no false saved-reminder claim */ }
}


let uncertainPrompt = null;
try { uncertainPrompt = sessionStorage.getItem(UNCERTAIN_KEY); } catch (_) {}
let failedDisplay = null;
const UNCERTAIN_META_KEY = "kai.chat-uncertain-meta";
let uncertainMeta = null;
try {
  uncertainMeta = JSON.parse(sessionStorage.getItem(UNCERTAIN_META_KEY) || "null");
}
catch (_) {}
function countPromptTurns(turns, prompt) {
  return turns.filter(turn => turn.role === "user" && turn.content === prompt).length;
}
function clearUncertainDelivery() {
  uncertainPrompt = null;
  uncertainMeta = null;
  try {
    sessionStorage.removeItem(UNCERTAIN_KEY);
    sessionStorage.removeItem(UNCERTAIN_META_KEY);
  } catch (_) {}
}
async function checkUncertainDelivery(prompt) {
  if (!uncertainMeta || uncertainMeta.prompt !== prompt ||
      uncertainMeta.conversationId !== conversation ||
      !Number.isSafeInteger(uncertainMeta.priorMatches))
    throw new Error("The earlier delivery cannot be verified safely. " +
      "Keep this draft and start a separate chat if needed.");
  const response = await fetch(`/memory/conversations/${conversation}/turns`);
  if (!response.ok)
    throw new Error("History is unavailable. Reconnect before retrying.");
  const turns = await response.json();
  return countPromptTurns(turns, prompt) > uncertainMeta.priorMatches;
}
function parseChatStreamFrame(frame) {
  const kind = (frame.match(/^event: (.*)$/m) || [])[1];
  const body = (frame.match(/^data: (.*)$/m) || [])[1];
  if (!kind || !body) return null;
  const payload = JSON.parse(body);
  if (kind === "error")
    throw new Error(payload.hint || payload.detail || payload.error ||
      "Kai's reply stream failed.");
  return {kind, payload};
}
async function readChatStream(response, onEvent) {
  if (!response.body) throw new Error("The reply stream was unavailable.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "", completed = null, answerText = "";
  try {
    for (;;) {
      const {value, done} = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, {stream:true});
      const frames = buffer.split(/\\r?\\n\\r?\\n/);
      buffer = frames.pop();
      for (const frame of frames) {
        const parsed = parseChatStreamFrame(frame);
        if (!parsed) continue;
        if (parsed.kind === "done") {
          if (completed) throw new Error("The reply stream completed twice.");
          completed = parsed.payload;
        } else if (parsed.kind === "token") {
          if (completed)
            throw new Error("The reply stream continued after completion.");
          answerText += parsed.payload.text || "";
        }
        onEvent(parsed);
      }
    }
    if (!completed)
      throw new Error("The reply stream ended before completion. " +
        "Check delivery before retrying.");
    if (!completed.pending_tool && !answerText.trim())
      throw new Error("The reply stream ended without an answer.");
    return completed;
  } catch (error) {
    try { await reader.cancel(); } catch (_) {}
    throw error;
  } finally {
    reader.releaseLock();
  }
}
document.getElementById("compose").addEventListener("submit", async (event) => {
  event.preventDefault();
  let deepThink = event.submitter?.id === "deep-think";
  const prompt = say.value.trim();
  if (!prompt || send.disabled || recording) return;
  await syncReady;
  if (pendingActiveId) {
    setSyncStatus("Choose Use current chat to keep this draft together");
    return;
  }
  if (uncertainPrompt && uncertainPrompt !== prompt) {
    setConversationStatus("Check the previous delivery first, or start a new chat.",
      "warning");
    return;
  }
  if (uncertainPrompt === prompt) {
    try {
      if (await checkUncertainDelivery(prompt)) {
        await showServerConversation(conversation, true);
        if (say.value.trim() === prompt) say.value = "";
        clearUncertainDelivery();
        failedDisplay = null;
        try { if (!say.value) sessionStorage.removeItem(DRAFT_KEY); } catch (_) {}
        setConversationStatus("Your earlier message arrived; conversation restored.");
        return;
      }
      deepThink = uncertainMeta.deepThink;
      clearUncertainDelivery();
    } catch (error) {
      setConversationStatus(friendlyChatError(error), "warning");
      return;
    }
  }

  if (deepThink && !(await refreshDeepThink())) {
    setConversationStatus(deepThinkReason.textContent + " Your draft is kept.",
      "warning");
    return;
  }

  send.disabled = true; mic.disabled = true;
  deepThinkButton.disabled = true;
  conversationBusy = true;
  voice.unlock();                   // keep audio unlock in the submit gesture
  const turnStartedAt = performance.now();
  setConversationStatus(deepThink
    ? "Deep Think is checking the available compute…" : "Kai is thinking…", "busy");
  let answer = null;
  let promptBubble = null;
  let first = true;
  let completedTurn = null;
  let requestIssued = false;

  try {
    await historyReady;
    const id = await conversationId();
    const historyResponse = await fetch(`/memory/conversations/${id}/turns`);
    if (!historyResponse.ok)
      throw new Error("History is unavailable. Your message has not been sent.");
    const priorMatches = countPromptTurns(await historyResponse.json(), prompt);
    if (say.value.trim() !== prompt)
      throw new Error("Your draft changed while Kai checked history. " +
        "Review it and send again.");
    uncertainPrompt = prompt;
    uncertainMeta = {prompt, deepThink, conversationId: id, priorMatches};
    try {
      sessionStorage.setItem(DRAFT_KEY, prompt);
      sessionStorage.setItem(UNCERTAIN_KEY, prompt);
      sessionStorage.setItem(UNCERTAIN_META_KEY, JSON.stringify(uncertainMeta));
    } catch (_) {}
    voice.stop();
    voice.beginTurn("text");
    if (failedDisplay?.prompt === prompt) {
      failedDisplay.bubble?.remove();
      failedDisplay.error?.remove();
      failedDisplay = null;
    }
    promptBubble = bubble("you", prompt);
    say.value = ""; say.style.height = "auto";
    if (!deepThink && /^remind me tomorrow to /i.test(prompt))
      scheduleConversationReminder(prompt, id);
    if (!deepThink && / tomorrow[.!?]?$/i.test(prompt))
      suggestFromConversation(prompt, id);
    answer = bubble("kai", "");
    answer.innerHTML =
      '<span class="dots"><span></span><span></span><span></span></span>';
    const spoken = sentences((line) => voice.say(line));
    if (deepThink) {
      requestIssued = true;
      const response = await fetch("/chat/deep-think", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({prompt, conversation_id: await conversationId(),
          device_id: deviceControl.value}),
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const result = await response.json();
      if (!result.text?.trim()) throw new Error("Deep Think ended without an answer.");
      if (result.notice) bubble("kai", result.notice);
      answer.textContent = result.text;
      answer.dataset.device = `${result.node} · ${result.model}`;
      answer.title = `Answered on ${result.node} with ${result.model}`;
      spoken.push(result.text); spoken.flush();
      voice.endTurn();
      setConversationStatus(
        `Deep Think replied · ${result.node} · ${result.model} · ${
          ((performance.now() - turnStartedAt) / 1000).toFixed(1)}s`, "ready");
      clearUncertainDelivery();
      failedDisplay = null;
      try { if (!say.value) sessionStorage.removeItem(DRAFT_KEY); } catch (_) {}
      return;
    }
    requestIssued = true;
    const response = await fetch("/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt,
        conversation_id: await conversationId(),
        device_id: deviceControl.value,
        ...currentHints(),
        recall: !memoryPause.checked,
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
    completedTurn = await readChatStream(response, ({kind, payload}) => {
        if (kind === "start") {
          if (payload.degraded?.length)
            setConversationStatus("Some conversation context is unavailable.",
              "warning");
          return;
        }
        if (kind === "tool") {
          setConversationStatus(
            `Kai is using ${payload.tool || "a capability"}…`, "busy");
          return;
        }
        if (kind === "persona") {
          // "Switch to Rin": the reply that follows is her greeting, and
          // the next message belongs to the fresh conversation.
          followPersona(payload, answer);
          return;
        }
        if (kind !== "token") return;
        const token = payload.text || "";
        if (first && token) {
          answer.textContent = "";
          first = false;
          startTalking();
          setConversationStatus("Kai is replying…", "busy");
        }
        answer.textContent += token;
        spoken.push(token);
        log.scrollTop = log.scrollHeight;
    });
    spoken.flush();
    voice.endTurn();
    if (completedTurn?.route) {
      const {node, model, reason} = completedTurn.route;
      const routeLabel = [node, model].filter(Boolean).join(" · ");
      if (routeLabel) {
        answer.dataset.device = routeLabel;
        answer.title = reason ? `Answered via ${routeLabel}: ${reason}`
          : `Answered via ${routeLabel}`;
      }
    }
    if (completedTurn?.pending_tool) {
      answer.textContent = "Kai is waiting for your approval. " +
        "Open System status to review it.";
      setConversationStatus("Approval needed before Kai can continue", "warning");
    } else if (completedTurn?.stopped) {
      setConversationStatus(`Reply stopped: ${completedTurn.stopped}`, "warning");
    } else {
      showMemoryContext(answer, completedTurn?.memory_context);
      setConversationStatus(`Reply complete · ${
        ((performance.now() - turnStartedAt) / 1000).toFixed(1)}s${
        completedTurn?.route?.node ? ` · ${completedTurn.route.node}` : ""}`, "ready");
    }
    clearUncertainDelivery();
    failedDisplay = null;
    try { if (!say.value) sessionStorage.removeItem(DRAFT_KEY); } catch (_) {}
  } catch (err) {
    voice.stop();
    voice.endTurn();
    answer?.remove();
    if (!requestIssued) clearUncertainDelivery();
    if (!say.value.trim()) say.value = prompt;
    try {
      sessionStorage.setItem(DRAFT_KEY, say.value);
    } catch (_) {}
    setSyncStatus(requestIssued ? "Delivery unconfirmed · draft kept for verification"
      : "History unavailable · message not sent");
    setConversationStatus(requestIssued
      ? "Reply interrupted · check delivery before retrying"
      : "Message not sent · history must reconnect first", "warning");
    const error = bubble("err", friendlyChatError(err));
    failedDisplay = {prompt, bubble:promptBubble, error};
    const retry = document.createElement("button");
    retry.type = "button";
    retry.className = "retry-send";
    retry.textContent = "Check and retry";
    retry.setAttribute("aria-label",
      "Safely check whether the message arrived, then retry");
    retry.addEventListener("click", () => {
      if (send.disabled || recording) return;
      const draft = say.value.trim();
      if (draft && draft !== prompt) {
        setConversationStatus("Keep or clear your current draft before retrying.",
          "warning");
        say.focus();
        return;
      }
      say.value = prompt;
      say.dispatchEvent(new Event("input", {bubbles:true}));
      document.getElementById("compose").requestSubmit(deepThink
        ? document.getElementById("deep-think") : send);
    });
    error.appendChild(retry);
  } finally {
    stopTalking();
    send.disabled = false; mic.disabled = false;
    conversationBusy = false;
    deepThinkButton.disabled = !deepThinkReady;
    say.focus();
  }
});
if (shell.classList.contains("chat-open")) say.focus({preventScroll: true});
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
const loading = document.getElementById("avatar-loading");
const slowLoad = setTimeout(() => {
  if (!host.classList.contains("ready"))
    loading.textContent = "Kai is taking longer to appear. " +
      "Check the connection or reload the page.";
}, 30000);
const note = (text) => {
  clearTimeout(slowLoad);
  loading.hidden = true;
  const scenes = document.getElementById("quick-scene");
  scenes.disabled = true;
  scenes.replaceChildren(new Option("Scenes unavailable", ""));
  document.getElementById("scene-switch-status").textContent =
    "Scenes need the avatar to load";
  host.innerHTML = '<p class="avatar-note">' + text + "</p>";
  host.classList.add("ready");
};

if (!window.WebGLRenderingContext) {
  note("This device can't show the 3D avatar (no WebGL).");
} else {
  // Full body by default; preserve the user's saved choice. `?framing=` wins.
  let framing = "full";
  try { framing = localStorage.getItem("kai.framing") || "full"; } catch {}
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
    // Keep Wardrobe beside the room controls, clear of System status and Settings.
    hudContainer: document.getElementById("wardrobe-dock"),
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
      if (avatar && avatar.vrm) {
        clearTimeout(slowLoad);
        loading.hidden = true;
        host.classList.add("ready");
      }
      else note("Kai's avatar could not load.");
    })
    .catch(() => note("Kai's avatar could not load."));
}
"""

PAGE: Final[str] = (
    '<!doctype html>\n<html lang="en">\n<head>\n'
    '<meta charset="utf-8">\n'
    '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
    "<title>Kai</title>\n"
    + _IMPORTMAP
    + "<style>"
    + THEME_STYLE
    + _STYLE
    + _GAME_STYLE
    + "</style>\n</head>\n"
    "<body>\n"
    + _BODY
    + "<script>\n"
    + _JS
    + "\n</script>\n"
    + '<script type="module">import { mountUiCheck } from "/avatar/ui-check.js";'
    + "mountUiCheck();</script>\n"
    + '<script type="module">import { mountRoomInfo } from "/avatar/room-info.js";'
    + "mountRoomInfo();</script>\n"
    + '<script type="module">\n'
    + _AVATAR_JS
    + "\n</script>\n</body>\n</html>\n"
)


def render() -> str:
    """The page. Constant: every value on it arrives from the bus or `/status`."""
    return PAGE
