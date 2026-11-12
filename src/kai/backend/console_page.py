"""What is waiting for you, and what Kai is doing.

The reason this exists is the first section, not the other two. Kai stops before
every write and asks, and `docs/planner.md` defends that on the grounds that
somebody deciding needs to see all fourteen writes at once to notice the
thirteenth is wrong. Until this page, that person could not see them: answering a
batch meant reading `GET /runs/{id}`, finding proposal ids in JSON, and
hand-writing a `POST`. A safety model that awkward is under steady pressure to be
switched off, and the pressure comes from friction rather than from anybody
disagreeing with it.

Rendered with f-strings and `html.escape`, following `device_page.py` and
`diary/page.py`: no template engine, because a template engine means template
*files*, package data in `pyproject.toml`, and a second way for an install to be
subtly broken. The same argument rules out a framework and a build step.

## What is deliberately absent

Memory, knowledge, diary entries and conversation transcripts. The diary cookie
is allowed to render this page, and that widening is only defensible while what
it exposes is *status and pending actions*. A console that also showed what Kai
remembers would turn a deliberately tiny credential into a general-purpose read
one, and the argument for scoping it would be gone.

Specification: `specs/32-console.md`
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from html import escape
from typing import Any

from kai.backend.ui_theme import THEME_STYLE

STYLE = """
:root {
  color-scheme: light dark;
  --bg: #fbfaf7;
  --card: #ffffff;
  --ink: #1e1c1a;
  --muted: #6d675f;
  --rule: #e2ddd4;
  --waiting: #b5761f;
  --ok: #2f7d63;
  --bad: #a8402f;
  --accent: #2c6ea8;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #16150f;
    --card: #1f1e17;
    --ink: #ece7dc;
    --muted: #9a938a;
    --rule: #322f26;
    --card-shadow: none;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0; padding: 1.5rem 1rem 4rem;
  background: var(--bg); color: var(--ink);
  font: 15px/1.55 ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
}
main { max-width: 54rem; margin: 0 auto; }
h1 { font-size: 1.35rem; margin: 0 0 .25rem; letter-spacing: -.01em; }
h2 {
  font-size: .8rem; text-transform: uppercase; letter-spacing: .09em;
  color: var(--muted); margin: 2.25rem 0 .75rem; font-weight: 600;
}
.sub { color: var(--muted); margin: 0 0 .5rem; font-size: .9rem; }
.card {
  background: var(--card); border: 1px solid var(--rule);
  border-radius: 10px; padding: 1rem 1.1rem; margin-bottom: .85rem;
}
.card.waiting { border-left: 3px solid var(--waiting); }
.goal { font-weight: 600; margin: 0 0 .1rem; }
.meta { color: var(--muted); font-size: .85rem; margin: 0 0 .75rem; }
ul.writes { list-style: none; margin: 0; padding: 0; }
ul.writes li {
  display: flex; gap: .65rem; align-items: flex-start;
  padding: .55rem 0; border-top: 1px solid var(--rule);
}
ul.writes input { margin-top: .3rem; flex: none; width: 1rem; height: 1rem; }
.tool {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: .85rem;
}
.perm {
  font-size: .7rem; text-transform: uppercase; letter-spacing: .06em;
  color: var(--bad); font-weight: 600; margin-left: .4rem;
}
.target { color: var(--muted); font-size: .85rem; }
.conflict { color: var(--waiting); font-size: .82rem; }
.actions { margin-top: .9rem; display: flex; gap: .5rem; align-items: center; }
button {
  min-height: 48px; min-width: 48px; touch-action: manipulation;
  font: inherit; font-weight: 600; padding: .45rem .9rem; border-radius: 7px;
  border: 1px solid var(--rule); background: var(--card); color: var(--ink);
  cursor: pointer;
}
button.go { background: var(--accent); border-color: var(--accent); color: #fff; }
button.no { color: var(--bad); }
.rule {
  color: var(--muted); font-size: .82rem; margin: .7rem 0 0;
  border-top: 1px solid var(--rule); padding-top: .6rem;
}
button:disabled { opacity: .5; cursor: default; }
.said { font-size: .87rem; color: var(--muted); margin-left: .3rem; }
.rows {
  display: grid; grid-template-columns: auto 1fr;
  gap: .3rem 1rem; font-size: .9rem;
}
.rows dt { color: var(--muted); }
.rows dd { margin: 0; }
.pill {
  display: inline-block; padding: .1rem .5rem; border-radius: 999px;
  font-size: .75rem; font-weight: 600; border: 1px solid var(--rule);
}
.pill.bad { color: var(--bad); border-color: var(--bad); }
.pill.ok { color: var(--ok); border-color: var(--ok); }
.pill.warn { color: var(--waiting); border-color: var(--waiting); }
.empty { color: var(--muted); font-style: italic; }
.left { color: var(--muted); }
.soon { color: var(--waiting); font-weight: 600; }
.gone { color: var(--bad); font-weight: 600; }
.stopped {
  background: var(--bad); color: #fff; padding: .8rem 1rem;
  border-radius: 10px; margin-bottom: 1rem; font-weight: 600;
}
footer { color: var(--muted); font-size: .8rem; margin-top: 3rem; }
.use {
  display: grid; grid-template-columns: 11rem 1fr auto;
  gap: .2rem .8rem; align-items: center; margin-bottom: .5rem;
}
.use-name {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: .84rem; overflow: hidden; text-overflow: ellipsis;
}
.bar { background: var(--rule); border-radius: 999px; height: .5rem; }
.bar span {
  display: block; height: 100%; border-radius: 999px; background: var(--accent);
}
.use-n { font-size: .84rem; white-space: nowrap; }
.use-t {
  grid-column: 2 / -1; color: var(--muted); font-size: .78rem;
}
.asof { color: var(--muted); font-size: .8rem; }
.noticed {
  border: 1px solid var(--waiting); background: rgba(181, 118, 31, 0.10);
  border-radius: 10px; padding: 0.8rem 0.95rem; margin: 0 0 1rem;
}
.noticed .what { font-weight: 600; margin: 0; }
.noticed .summary { color: var(--muted); font-size: 0.88rem; margin: 0.25rem 0 0.7rem; }
.noticed button { margin-right: 0.4rem; }
.noticed .item {
  border-top: 1px solid var(--rule); padding: 0.6rem 0 0; margin: 0.7rem 0 0;
}
.noticed .item p { margin: 0 0 0.45rem; overflow-wrap: anywhere; }
.noticed .item .when { color: var(--muted); font-size: 0.78rem; }

details.token {
  display: block; margin: .6rem 0 0; font-size: .85rem; color: var(--muted);
}
details.token summary { cursor: pointer; }
details.token label { display: block; margin-top: .5rem; }
details.token input {
  display: block; width: 100%; margin-top: .3rem; padding: .45rem .6rem;
  border: 1px solid var(--rule); border-radius: 7px;
  background: var(--bg); color: var(--ink); font: inherit;
}
.compute {
  position: sticky; top: 0; z-index: 5; margin: 0 0 1rem;
  background: var(--card); border: 1px solid var(--rule); border-radius: 10px;
  padding: .55rem .8rem; display: flex; flex-wrap: wrap; gap: .4rem 1.1rem;
  align-items: center; font-size: .82rem;
}
.compute .grp { display: flex; flex-wrap: wrap; align-items: center;
  gap: .3rem .4rem; min-width: 0; }
.compute .k { color: var(--muted); text-transform: uppercase;
  letter-spacing: .07em; font-size: .68rem; }
.compute .chip { border: 1px solid var(--rule); border-radius: 999px;
  padding: .08rem .55rem; white-space: nowrap; }
.compute .chip.warn { border-color: var(--waiting); color: var(--waiting); }
.compute .chip.bad { border-color: var(--bad); color: var(--bad); }
.compute .chip.live { border-color: var(--accent); color: var(--accent); }
.compute .bar { width: 7rem; height: .45rem; border-radius: 999px;
  background: var(--rule); overflow: hidden; }
.compute .bar i { display: block; height: 100%; background: var(--ok); }
.compute .bar.warn i { background: var(--waiting); }
.compute .bar.bad i { background: var(--bad); }
.compute .spin { width: .7rem; height: .7rem; border-radius: 50%;
  border: 2px solid var(--rule); border-top-color: var(--accent);
  animation: spin .8s linear infinite; display: inline-block; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .compute .spin { animation: none; } }
/* Phase 18: the same server-rendered console, arranged for quick scanning. */
:root { --bg: #f4f0e8; --card: #fffdf9; --ink: #24231f;
  --muted: #595d60; --rule: #d9d2c7; --accent: #275b70;
  --ok: #17654b; --bad: #a32f31; --waiting: #8a580e; }
body { padding: 0 1rem 3rem; background: radial-gradient(circle at 85% 0%, #e7ece8,
  transparent 36%), var(--bg); }
main { max-width: 78rem; }
.mast { padding: 1.5rem 0 1.15rem; display: flex; justify-content: space-between;
  align-items: flex-start; gap: 1rem; }
.mast h1 { font-size: clamp(1.75rem, 3vw, 2.65rem); letter-spacing: -.035em; }
.mast .sub { max-width: 43rem; }
.summary { display: inline-flex; align-items: center; gap: .45rem; border-radius: 999px;
  padding: .35rem .7rem; border: 1px solid var(--rule); background: var(--card);
  font-size: .86rem; font-weight: 700; white-space: nowrap; }
.summary.ok { color: var(--ok); }.summary.bad { color: var(--bad); }
.summary.warn { color: var(--waiting); }
.jump { display: flex; flex-wrap: wrap; gap: .55rem; margin: 0 0 1.2rem; }
.jump a { color: var(--accent); background: var(--card); border: 1px solid var(--rule);
  border-radius: 999px; padding: .42rem .8rem; min-height: 44px; display: inline-flex;
  align-items: center; text-decoration: none; font-weight: 650; }
.jump a:focus-visible, button:focus-visible, input:focus-visible { outline: 3px solid
  var(--accent); outline-offset: 2px; }
.section { margin: 1.4rem 0 2rem; scroll-margin-top: 1rem; }
.section h2 { font-size: 1rem; text-transform: none; letter-spacing: 0;
  color: var(--ink); margin: 0 0 .7rem; }
.section-note { color: var(--muted); margin: -.3rem 0 .8rem; }
.grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .9rem; }
.grid > .card { margin: 0; min-width: 0; }
.system-card { min-height: 12rem; }
.system-card h3 { margin: 0 0 .45rem; font-size: 1.1rem; }
.system-card dl { display: grid; grid-template-columns: 7rem minmax(0,1fr); gap:
  .25rem .65rem;
  margin: .6rem 0 0; font-size: .88rem; }
.system-card dt { color: var(--muted); }.system-card dd { margin: 0; overflow-wrap:
  anywhere; }
.alerts { display: grid; gap: .5rem; margin-bottom: 1rem; }
.alert { border: 1px solid var(--rule); border-left: 4px solid var(--waiting);
  border-radius: 8px; background: var(--card); padding: .65rem .8rem; }
.alert.bad { border-left-color: var(--bad); }.alert p { margin: .1rem 0 0; color:
  var(--muted); }
.activity-list { display: grid; gap: .5rem; }
.activity-row { background: var(--card); border: 1px solid var(--rule);
  border-radius: 8px; padding: .65rem .8rem; }
.activity-row strong { display: block; }.activity-row small { color: var(--muted); }
.compute { position: static; margin: .6rem 0; box-shadow: none; }
.card { border-radius: 12px; box-shadow: 0 8px 26px rgba(55,45,28,.045); }
@media (max-width: 700px) { .grid { grid-template-columns: 1fr; }
  .mast { display: block; }.summary { margin-top: .6rem; }
  .actions { flex-wrap: wrap; }.rows { grid-template-columns: 1fr; }
  .system-card dl { grid-template-columns: 6rem minmax(0,1fr); } }
@media (prefers-color-scheme: dark) { :root { --bg: #181b1b; --card: #232827;
  --ink: #f3f0e9; --muted: #b7bcb7; --rule: #59615d; --accent: #91cde0;
  --ok: #83d9b5; --bad: #ffa5a0; --waiting: #f1c578; } }
"""

STYLE += (
    THEME_STYLE
    + """
/* The operations book belongs to the same room as Kai, with firmer hierarchy. */
:root {
  --bg:var(--kai-paper); --card:var(--kai-surface); --ink:var(--kai-ink);
  --muted:var(--kai-muted); --rule:var(--kai-border);
  --ok:var(--kai-good); --bad:var(--kai-bad); --waiting:var(--kai-gold);
  --accent:var(--kai-forest);
}
body {
  font-family:var(--kai-ui); color:var(--kai-ink);
  background: radial-gradient(ellipse at 90% 0%, rgba(120,159,138,.17), transparent
    44%),
    repeating-linear-gradient(90deg, transparent 0 114px, rgba(83,67,43,.022) 115px
      116px),
    var(--kai-paper);
  padding:1rem 1rem 3rem;
}
main { max-width:82rem; }
.mast {
  position:relative; padding:1.45rem 1.65rem; margin-bottom:.9rem;
  border:1px solid var(--kai-border); border-radius:22px;
  background:linear-gradient(115deg, var(--kai-raised), var(--kai-surface) 70%,
    rgba(173,123,58,.12)); box-shadow:var(--kai-shadow);
  align-items:center;
}
.mast::after { content:""; position:absolute; inset:.35rem; pointer-events:none;
  border:1px solid rgba(173,123,58,.22); border-radius:17px; }
.mast-identity { display:flex; gap:.85rem; align-items:center; min-width:0; }
.mast h1 { font:clamp(1.9rem,3.1vw,2.8rem)/1.05 var(--kai-display);
  letter-spacing:-.035em; color:var(--kai-ink); }
.mast .sub { margin:.35rem 0 0; color:var(--kai-muted); max-width:48rem; }
.mast a, footer a { color:var(--kai-forest); }
.mast-actions { display:flex; flex-direction:column; gap:.4rem; align-items:flex-end;
  z-index:1; }
.mast-shortcuts { display:flex; flex-wrap:wrap; justify-content:flex-end;
  gap:.45rem; }
.mast-shortcuts .mast-button {
  display:inline-flex; align-items:center; justify-content:center;
  min-width:48px; min-height:48px; padding:.45rem .9rem;
  border:1px solid var(--kai-border); border-radius:11px;
  background:var(--kai-surface); color:var(--kai-forest);
  font:700 .9rem/1.2 var(--kai-ui); text-decoration:none; cursor:pointer;
}
.mast-shortcuts .mast-button:hover { background:var(--kai-raised); }
.mast-shortcuts .mast-button.primary {
  color:var(--kai-surface); background:var(--kai-forest);
  border-color:var(--kai-forest);
}
.mast-shortcuts .mast-button.primary:hover { background:var(--kai-forest-hover); }
.mast-shortcuts .mast-button:focus-visible {
  outline:3px solid var(--kai-gold); outline-offset:2px;
}
.summary { background:var(--kai-raised); border-color:var(--kai-border);
  box-shadow:0 2px 0 rgba(83,64,37,.13); }
.summary::before, .pill::before { content:""; display:inline-block; width:.55rem;
  height:.55rem; margin-right:.15rem; border-radius:50%; background:currentColor; }
.decision-count { font-size:.82rem; font-weight:700; text-decoration:none; }
.jump { position:sticky; top:.35rem; z-index:6; padding:.35rem;
  width:max-content; max-width:100%; border:1px solid var(--kai-border);
  border-radius:16px; background:var(--kai-surface); box-shadow:var(--kai-shadow);
  gap:.25rem; margin:0 0 1.3rem; }
.jump a { color:var(--kai-ink); background:transparent; border-color:transparent;
  border-radius:11px; min-height:48px; padding:.5rem .9rem; }
.jump a:hover, .jump a:focus-visible { color:var(--kai-forest);
  background:rgba(173,123,58,.14); border-color:var(--kai-border); }
.section { scroll-margin-top:5.3rem; margin:1.4rem 0 2.2rem; }
.section > h2:first-child { display:flex; align-items:center; gap:.55rem;
  font:clamp(1.35rem,2vw,1.75rem)/1.1 var(--kai-display);
  margin:0 0 .8rem; color:var(--kai-ink); }
.chapter-number { display:grid; place-items:center; width:2rem; height:2rem;
  border:1px solid var(--kai-gold); border-radius:50%;
  color:var(--kai-forest); background:var(--kai-raised);
  font:700 .65rem var(--kai-ui); letter-spacing:.05em; }
.section > h2:not(:first-child) { font:1.25rem/1.2 var(--kai-display);
  color:var(--kai-ink); margin:1.4rem 0 .65rem; }
.section-note { color:var(--kai-muted); }
.card, .alert, .activity-row, .compute {
  border:1px solid var(--kai-border); background:var(--kai-surface);
  box-shadow:0 5px 18px rgba(67,52,31,.055);
}
.card { border-radius:16px; }
.grid { gap:.85rem; }
.system-card { position:relative; overflow:hidden; min-height:14rem;
  background:linear-gradient(155deg, var(--kai-raised), var(--kai-surface)); }
.system-card::after { content:""; position:absolute; width:7.5rem; height:7.5rem;
  right:-2rem; top:-2.5rem; border:1px solid rgba(173,123,58,.2);
  border-radius:50%; pointer-events:none; }
.system-card h3 { display:flex; align-items:center; gap:.55rem;
  font:1.35rem/1.1 var(--kai-display); }
.machine-glyph { display:grid; place-items:center; width:2rem; height:2rem;
  flex:none; border-radius:10px; color:var(--kai-forest);
  border:1px solid var(--kai-border); background:var(--kai-paper);
  font:1.1rem/1 var(--kai-display); }
.system-card dl { grid-template-columns:7.4rem minmax(0,1fr); gap:.4rem .7rem; }
.system-card dt { color:var(--kai-muted); font-weight:650; }
.system-card dd { color:var(--kai-ink); }
.pill { line-height:1.65; background:var(--kai-raised); }
.alert { border-radius:12px; border-left:4px solid var(--kai-gold);
  background:var(--kai-raised); }
.alert.bad { border-left-color:var(--kai-bad); }
.alert strong { color:var(--kai-ink); }
.alert p { color:var(--kai-muted); }
.activity-row { border-radius:13px; border-left:3px solid var(--kai-forest); }
.activity-row strong { font-family:var(--kai-display); font-size:1.12rem; }
.activity-row small { color:var(--kai-muted); font-size:.82rem; }
.compute { border-radius:13px; }
.compute .chip { background:var(--kai-raised); }
.card.waiting { border-left:4px solid var(--kai-gold);
  background:linear-gradient(120deg, var(--kai-raised), var(--kai-surface)); }
.card.waiting .goal { font:1.25rem/1.2 var(--kai-display); }
button { border-radius:11px; font-weight:700; }
button.go { color:var(--kai-surface); background:var(--kai-forest);
  border-color:var(--kai-forest); }
button.go:hover { background:var(--kai-forest-hover); }
button.no { color:var(--kai-bad); }
details.token { padding:.75rem 1rem; border:1px solid var(--kai-border);
  border-radius:12px; background:var(--kai-surface); }
footer { border-top:1px solid var(--kai-border); padding-top:1rem; }
@media (max-width:900px) {
  body { padding:.45rem .55rem 2rem; }
  .mast { padding:1.2rem; }
  .mast-identity { align-items:flex-start; }
  .mast-actions { align-items:flex-start; margin:.7rem 0 0 3.3rem; }
  .mast-shortcuts { justify-content:flex-start; }
  .jump { width:100%; justify-content:space-around; flex-wrap:wrap; }
  .jump a { flex:1; justify-content:center; padding:.5rem .55rem; }
  .grid { grid-template-columns:1fr; }
  .system-card dl { grid-template-columns:6.7rem minmax(0,1fr); }
}
@media (prefers-reduced-motion: reduce) {
  .compute .spin { animation:none; }
}
"""
)

# Kept small and readable on purpose. The page is server-rendered and this is the
# only script on it: approving needs the token as a header, and a browser cannot
# put a header on a form post. Everything else works with scripting off.
SCRIPT = """
const KEY = 'kai-token';
function token() {
  let t = sessionStorage.getItem(KEY);
  if (!t) {
    t = (document.getElementById('token') || {}).value || '';
    if (t) sessionStorage.setItem(KEY, t);
  }
  return t;
}
// "Approve selected" with nothing selected posts an empty list, and an empty
// list refuses everything - a button saying approve doing the opposite of what
// it says. So it stays disabled until something is chosen, and refusing is its
// own button that says so.
// What Kai worked out and nobody agreed to. Fetched with the signed-in cookie;
// the state-changing agree/forget controls still require the API token.
async function showNoticed() {
  const said = document.getElementById('noticed-said');
  const list = document.getElementById('noticed-list');
  said.textContent = ' loading...';
  let rows;
  try {
    const response = await fetch('/memory/observed?kind=preference', {
      credentials: 'same-origin',
    });
    if (!response.ok) {
      said.textContent = response.status === 401
        ? ' that token was not accepted' : ` failed (${response.status})`;
      return;
    }
    rows = await response.json();
  } catch (error) {
    said.textContent = ' ' + error;
    return;
  }
  said.textContent = '';
  document.getElementById('show-noticed').hidden = true;
  list.replaceChildren();
  rows.forEach((row) => list.appendChild(noticedItem(row)));
}

function noticedItem(row) {
  const item = document.createElement('div');
  item.className = 'item';
  const text = document.createElement('p');
  text.textContent = row.content;
  const when = document.createElement('span');
  when.className = 'when';
  when.textContent = row.source ? ` from ${row.source}` : '';
  text.appendChild(when);
  item.appendChild(text);

  const yes = document.createElement('button');
  yes.className = 'go';
  yes.textContent = 'Agree';
  const no = document.createElement('button');
  no.textContent = 'Forget it';
  const said = document.createElement('span');
  said.className = 'said';
  item.append(yes, no, said);

  // One at a time, and no "agree to all". Agreeing to eleven things at once is
  // not agreeing to eleven things.
  const act = async (method, path, done) => {
    yes.disabled = no.disabled = true;
    said.textContent = ' ...';
    try {
      const response = await fetch(path, {
        method, headers: {'authorization': 'Bearer ' + token()},
      });
      said.textContent = response.ok ? ` ${done}` : ` failed (${response.status})`;
      if (!response.ok) yes.disabled = no.disabled = false;
    } catch (error) {
      said.textContent = ' ' + error;
      yes.disabled = no.disabled = false;
    }
  };
  yes.addEventListener('click', () =>
    act('POST', `/memory/${row.id}/confirm`, 'agreed - this now shapes replies'));
  no.addEventListener('click', () =>
    act('DELETE', `/memory/${row.id}`, 'forgotten'));
  return item;
}

// The rung above. Reading candidates uses the signed-in cookie; turning one
// into a personality trait still requires the API token.
async function showCandidates() {
  const said = document.getElementById('candidates-said');
  const list = document.getElementById('candidates-list');
  said.textContent = ' loading...';
  let rows;
  try {
    const response = await fetch('/memory/candidates', {
      credentials: 'same-origin',
    });
    if (!response.ok) {
      said.textContent = response.status === 401
        ? ' that token was not accepted' : ` failed (${response.status})`;
      return;
    }
    rows = await response.json();
  } catch (error) {
    said.textContent = ' ' + error;
    return;
  }
  said.textContent = '';
  document.getElementById('show-candidates').hidden = true;
  list.replaceChildren();
  rows.forEach((row) => list.appendChild(candidateItem(row)));
}

function candidateItem(row) {
  const item = document.createElement('div');
  item.className = 'item';
  const text = document.createElement('p');
  text.textContent = row.memory.content;
  const when = document.createElement('span');
  when.className = 'when';
  // The sources, not just the count. A number a person is asked to act on
  // should be checkable.
  when.textContent = ` \u00b7 seen in ${row.sources.join(', ')}`;
  text.appendChild(when);
  item.appendChild(text);

  // An adjective, because a preference is a sentence and a trait is not. No
  // default is offered: guessing the word would be the one piece of judgement
  // this whole ladder exists to leave with a person.
  const word = document.createElement('input');
  word.type = 'text';
  word.placeholder = 'one adjective, e.g. concise';
  const go = document.createElement('button');
  go.className = 'go';
  go.textContent = 'Make this a trait';
  const said = document.createElement('span');
  said.className = 'said';
  item.append(word, go, said);

  go.addEventListener('click', async () => {
    const trait = word.value.trim();
    if (!trait) { said.textContent = ' give it a word first'; return; }
    go.disabled = true;
    said.textContent = ' ...';
    try {
      const response = await fetch('/personality/traits', {
        method: 'POST',
        headers: {
          'authorization': 'Bearer ' + token(),
          'content-type': 'application/json',
        },
        body: JSON.stringify({memory_id: row.memory.id, trait: trait}),
      });
      if (response.ok) {
        said.textContent = ` \u00b7 Kai is now ${trait}`;
        word.disabled = true;
      } else {
        const body = await response.json().catch(() => ({}));
        said.textContent = ' ' + (body.detail || `failed (${response.status})`);
        go.disabled = false;
      }
    } catch (error) {
      said.textContent = ' ' + error;
      go.disabled = false;
    }
  });
  return item;
}

// What Kai would suggest about what it noticed. A POST because it costs a
// generation, not because it changes anything - there is nothing in the reply
// to approve, and that is `specs/phase-4.md` §16 rather than an omission.
async function showAdvice() {
  const said = document.getElementById('advice-said');
  const list = document.getElementById('advice-list');
  const button = document.getElementById('show-advice');
  button.disabled = true;
  said.textContent = ' thinking, this takes a few seconds...';
  let rows;
  try {
    const response = await fetch('/observability/advice', {
      method: 'POST', credentials: 'same-origin',
    });
    if (!response.ok) {
      said.textContent = response.status === 401
        ? ' that token was not accepted' : ` failed (${response.status})`;
      button.disabled = false;
      return;
    }
    rows = await response.json();
  } catch (error) {
    said.textContent = ' ' + error;
    button.disabled = false;
    return;
  }
  button.hidden = true;
  said.textContent = rows.length ? '' : ' nothing to suggest';
  list.replaceChildren();
  rows.forEach((row) => {
    const item = document.createElement('div');
    item.className = 'item';
    const text = document.createElement('p');
    text.textContent = row.recommendation;
    const why = document.createElement('span');
    why.className = 'when';
    // The measurement travels with the advice. A recommendation on its own is
    // an opinion; this one is meant to be arguable.
    why.textContent = ' \u00b7 because ' + row.because;
    text.appendChild(why);
    item.appendChild(text);
    list.appendChild(item);
  });
}

document.addEventListener('click', (event) => {
  if (event.target.id === 'show-noticed') showNoticed();
  if (event.target.id === 'show-candidates') showCandidates();
  if (event.target.id === 'show-advice') showAdvice();
});

document.addEventListener('change', (event) => {
  const form = event.target.closest('form[data-run]');
  if (!form) return;
  const any = form.querySelectorAll('input[name=proposal]:checked').length > 0;
  form.querySelector('button.go').disabled = !any;
});
document.addEventListener('click', (event) => {
  const button = event.target.closest('button[data-reject]');
  if (!button) return;
  const form = button.closest('form[data-run]');
  form.dataset.refuse = '1';
  form.requestSubmit();
});
document.addEventListener('submit', async (event) => {
  const form = event.target;
  if (!form.dataset.run) return;
  event.preventDefault();
  const said = form.querySelector('.said');
  const t = token();
  if (!t) {
    document.getElementById('approval-credentials').open = true;
    said.textContent = 'open approval credentials below';
    return;
  }
  const refusing = form.dataset.refuse === '1';
  delete form.dataset.refuse;
  const approved = refusing ? [] : [...form.querySelectorAll(
    'input[name=proposal]:checked')].map((box) => Number(box.value));
  if (!refusing && approved.length === 0) {
    said.textContent = 'choose something first';
    return;
  }
  said.textContent = refusing ? 'refusing...' : 'approving...';
  try {
    const response = await fetch(`/runs/${form.dataset.run}/approve`, {
      method: 'POST',
      headers: {'content-type': 'application/json', 'authorization': 'Bearer ' + t},
      body: JSON.stringify({approved}),
    });
    if (!response.ok) {
      said.textContent = `refused (${response.status})`;
      return;
    }
    const run = await response.json();
    said.textContent = (refusing ? 'refused' : 'approved') +
      ` - ${run.awaiting} still waiting`;
    form.querySelectorAll('button').forEach((b) => { b.disabled = true; });
  } catch (error) {
    said.textContent = 'could not reach Kai';
  }
});
// -- the compute strip ---------------------------------------------------------
// Which model is in memory on which machine, how full the card is, and whether
// something is loading - asked every few seconds, because a model swap is over
// in ten and a page that renders once would never show it.
function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}
function group(key) {
  const g = el('span', 'grp');
  g.append(el('span', 'k', key));
  return g;
}
function gib(mib) { return (mib / 1024).toFixed(1); }
function short(model) { return String(model).split('/').pop(); }
function drawCompute(data) {
  const strip = document.getElementById('compute');
  strip.replaceChildren();
  for (const gpu of data.gpus) {
    const g = group(gpu.name.replace('NVIDIA GeForce ', ''));
    const share = gpu.memory_used_mib / gpu.memory_total_mib;
    const tone = share > 0.97 ? ' bad' : share > 0.9 ? ' warn' : '';
    const bar = el('span', 'bar' + tone);
    const fill = el('i');
    fill.style.width = Math.round(share * 100) + '%';
    bar.append(fill);
    g.append(bar, el('span', '', gib(gpu.memory_used_mib) + ' / '
      + gib(gpu.memory_total_mib) + ' GiB'),
      el('span', 'k', gpu.utilization_percent + '% busy, ' + gpu.temperature_c + ' C'));
    strip.append(g);
  }
  if (!data.gpus.length) {
    const g = group('GPU');
    g.append(el('span', 'chip warn', data.gpu_problem || 'not visible'));
    strip.append(g);
  }
  for (const node of data.nodes) {
    const g = group(node.label || node.name);
    if (!node.known) g.append(el('span', 'chip warn', 'no answer'));
    else if (!node.models.length) g.append(el('span', 'chip', 'nothing loaded'));
    for (const m of node.models) {
      const text = short(m.name) + ' ' + gib(m.vram_mib) + ' GiB'
        + (m.spilled ? ' - ' + Math.round(m.on_gpu * 100) + '% on GPU' : '');
      const chip = el('span', 'chip' + (m.spilled ? ' bad' : ''), text);
      if (m.spilled) chip.title = 'Part of this model is in system memory, '
        + 'which makes it several times slower.';
      g.append(chip);
    }
    strip.append(g);
  }
  for (const call of data.busy) {
    const g = group(call.state);
    g.append(el('span', 'spin'));
    g.append(el('span', 'chip live', short(call.model) + ' on '
      + (call.label || call.node || '?') + ' - ' + Math.round(call.seconds) + ' s'));
    strip.append(g);
  }
  const g = group('routes');
  for (const [job, r] of Object.entries(data.routes)) {
    const where = r.label || r.node;
    g.append(el('span', 'chip', job + ': ' + where + ' - ' + short(r.model)));
  }
  strip.append(g);
}
let lastCompute = null, lastComputeAt = null;
let lastWorkload = null, lastWorkloadAt = null;
function observedTime(value) {
  if (!value) return 'never';
  const then = new Date(value);
  if (Number.isNaN(then.getTime())) return 'unknown';
  const seconds = Math.max(0, Math.floor((Date.now() - then.getTime()) / 1000));
  const age = seconds < 60 ? `${seconds}s ago` :
    seconds < 3600 ? `${Math.floor(seconds / 60)}m ago` :
    `${Math.floor(seconds / 3600)}h ago`;
  return `${then.toLocaleTimeString()} · ${age}`;
}
function systemCard(name, node, workload, sampledAt, fresh, workloadAt) {
  const card = el('article', 'card system-card');
  const heading = el('h3');
  heading.append(el('span', 'machine-glyph', name === 'Venus' ? '✦' : '◈'),
    el('span', '', name));
  const current = !!node?.known && fresh;
  let status = !fresh && sampledAt ? 'stale' : !node || !node.known ? 'unavailable' :
    'healthy';
  if (name === 'Gaming PC' && status === 'healthy') {
    status = workload?.state === 'idle' ? 'available' :
      workload?.state === 'busy' ? 'busy' : workload?.state || 'unknown';
  }
  card.append(heading, el('span', 'pill ' +
    (['healthy', 'available'].includes(status) ? 'ok' :
    status === 'busy' || status === 'stale' || status === 'unknown' ? 'warn' :
      'bad'), status));
  const rows = el('dl');
  function row(key, value) { rows.append(el('dt', '', key), el('dd', '', value)); }
  row('Observed', observedTime(sampledAt) + (!fresh && sampledAt ? ' · cached' : ''));
  row('Device', node?.label || name);
  row('Link', node?.link || 'unknown');
  const models = node?.models || [];
  row('Models', current ? (models.length ? models.map(m =>
    `${short(m.name)} · ${gib(m.vram_mib)} GiB VRAM${m.spilled ? ' · CPU spill' : ''}`
  ).join('; ') : 'none resident') : 'unavailable');
  if (name === 'Gaming PC') {
    const state = workload?.state || 'unavailable';
    row('Workload', state + (workload?.reason ? ` · ${workload.reason}` : ''));
    row('Signal sample', observedTime(workload?.sampled_at) +
      (state === 'stale' ? ' · cached' : ''));
    const gpu = workload?.gpu_utilization_percent;
    const external = workload?.external_gpu_utilization_percent;
    row('GPU', workload?.gpu_name || 'unavailable');
    row('GPU use', state === 'idle' || state === 'busy' ?
      (gpu == null ? 'unavailable' : `${gpu}% total, including Kai`) :
      workload?.gpu_state || 'unavailable');
    row('Other GPU use', state === 'idle' || state === 'busy' ?
      (external == null ||
        workload?.gpu_attribution !== 'excludes_kai_model_processes' ?
        (workload?.gpu_unavailable_reason || 'attribution unavailable') :
        `${external}% excluding Kai's model processes`) :
      workload?.external_gpu_state || 'unavailable');
    row('Kai GPU access', workload?.gpu_eligible === true && state === 'idle' ?
      'available' : `paused · ${workload?.reason || 'no fresh eligibility signal'}`);
    row('CPU / RAM', workload?.cpu_utilization_percent == null ?
      (workload?.cpu_state || 'unavailable') :
      `${workload.cpu_utilization_percent}% CPU · ` +
      `${workload.ram_available_mib ?? '?'} MiB RAM available`);
    row('VRAM', workload?.vram_capacity_mib == null ? 'unavailable' :
      `${workload.vram_capacity_mib} MiB capacity · usage unavailable`);
    row('FPS', 'unavailable · no supported source');
  } else {
    const gpu = lastCompute?.gpus?.[0];
    row('GPU', gpu ? `${gib(gpu.memory_used_mib)} / ` +
      `${gib(gpu.memory_total_mib)} GiB · ${gpu.utilization_percent}%` :
      'unavailable');
  }
  card.append(rows);
  if (name === 'Gaming PC') {
    const stopped = workload?.state === 'paused' &&
      workload?.reason === 'AI use paused manually';
    const button = el('button', 'touch-action',
      stopped ? 'Resume PC AI' : 'Stop AI on Gaming PC');
    button.type = 'button';
    button.ariaLabel = stopped ? 'Resume Kai AI on Gaming PC after fresh checks' :
      'Stop new Kai AI on Gaming PC; active responses finish safely';
    button.onclick = async () => {
      const credential = token();
      if (!credential) {
        alert('Enter the API token in this tab to control PC AI.');
        return;
      }
      button.disabled = true;
      try {
        const action = stopped ? 'resume-ai' : 'stop-ai';
        const response = await fetch('/vision/workload/' + action, {
          method: 'POST', headers: {'authorization': 'Bearer ' + credential},
        });
        if (!response.ok) throw Error('Control failed (' + response.status + ')');
        await pollCompute();
      } catch (error) { alert(error.message); button.disabled = false; }
    };
    card.append(button);
  }
  return card;
}
function showTelemetry(data, workload, camera, sampledAt, fresh) {
  const cards = document.getElementById('system-cards');
  const nodes = data?.nodes || [];
  cards.replaceChildren(
    systemCard('Venus', nodes.find(n => n.local), null, sampledAt, fresh, null),
    systemCard('Gaming PC', nodes.find(n => n.name === 'gaming-pc'), workload,
      sampledAt, fresh, lastWorkloadAt));
  const activity = document.getElementById('compute-activity');
  activity.replaceChildren();
  for (const job of ['chat', 'vision', 'deep think']) {
    const route = data?.routes?.[job];
    const active = data?.busy?.find(call => call.node === route?.node && call.model
      === route?.model);
    const gated = job === 'deep think' && workload?.state !== 'idle';
    const state = !fresh ? 'stale' : active?.state ||
      (job === 'vision' ? camera?.state || 'unavailable' :
       gated ? 'unavailable' : route ? 'idle' : 'unavailable');
    const reason = job === 'vision' ? camera?.reason : gated ? workload?.reason : null;
    const line = el('div', 'activity-row');
    line.append(el('strong', '', job + ' · ' + state),
      el('small', '', (route ? `${route.label || route.node} · ${short(route.model)}`
        : 'No verified route')
        + (reason ? ` · ${reason}` : '')));
    activity.append(line);
  }
  if (['unavailable', 'unknown', 'stale'].includes(workload?.state)) {
    const alert = document.getElementById('workload-alert') || el('div', 'alert bad');
    alert.id = 'workload-alert';
    alert.replaceChildren(el('strong', '', 'Gaming PC workload signal unavailable'),
      el('p', '', 'Camera and Deep Think stay gated. Check the private ' +
        'workload endpoint and link from Venus; a model API response alone ' +
        'is not an idle signal.'));
    document.getElementById('alerts').append(alert);
  } else document.getElementById('workload-alert')?.remove();
  const pc = nodes.find(n => n.name === 'gaming-pc');
  if (!fresh || !pc?.known) {
    const alert = document.getElementById('pc-link-alert') || el('div', 'alert bad');
    alert.id = 'pc-link-alert';
    alert.replaceChildren(el('strong', '', 'Gaming PC model link unavailable'),
      el('p', '', 'Check the private link and model API from Venus. ' +
        'Kai continues on Venus; do not infer generation ability from ' +
        'cached node status.'));
    document.getElementById('alerts').append(alert);
  } else document.getElementById('pc-link-alert')?.remove();
}
async function pollCompute() {
  const [computeResult, workloadResult, cameraResult] = await Promise.allSettled([
    fetch('/nodes/compute', {credentials: 'same-origin'}).then(r => {
      if (!r.ok) throw Error('compute ' + r.status); return r.json(); }),
    fetch('/vision/workload', {credentials: 'same-origin'}).then(r => {
      if (!r.ok) throw Error('workload ' + r.status); return r.json(); }),
    fetch('/vision/camera/live', {credentials: 'same-origin'}).then(r => {
      if (!r.ok) throw Error('camera ' + r.status); return r.json(); }),
  ]);
  const data = computeResult.status === 'fulfilled' ? computeResult.value : null;
  const workload = workloadResult.status === 'fulfilled' ? workloadResult.value :
    {state: lastWorkload ? 'stale' : 'unavailable', reason: 'endpoint did not answer'};
  if (workloadResult.status === 'fulfilled') {
    lastWorkload = workload; lastWorkloadAt = new Date().toISOString();
  }
  if (data) { lastCompute = data; lastComputeAt = new Date().toISOString();
    drawCompute(data); }
  else document.getElementById('compute').textContent = 'Compute telemetry unavailable';
  const camera = cameraResult.status === 'fulfilled' ? cameraResult.value :
    {state: 'unavailable', reason: 'camera status endpoint did not answer'};
  showTelemetry(data || lastCompute, workload, camera, lastComputeAt, !!data);
}
if (document.getElementById('compute')) {
  pollCompute();
  setInterval(pollCompute, 10000);
}

"""


def _when(value: datetime | str | None) -> str:
    if value is None:
        return "never"
    if isinstance(value, str):
        return value
    return value.strftime("%d %b %H:%M")


def _writes(proposals: list[Any]) -> str:
    """One queued write per row, with everything a person needs to judge it.

    The summary is the manager's, not the model's: `tools.summarise` wrote it
    from the real arguments, so it says what would actually happen rather than
    what the model claimed it was doing.
    """
    rows = []
    for p in proposals:
        target = (
            f'<div class="target">{escape(str(p.target))}</div>' if p.target else ""
        )
        conflict = (
            f'<div class="conflict">also aimed at by '
            f"{', '.join('#' + str(c) for c in p.conflicts_with)}</div>"
            if p.conflicts_with
            else ""
        )
        rows.append(
            f'<li><input type="checkbox" name="proposal" value="{p.id}" '
            f'id="p{p.id}">'
            f'<div><label for="p{p.id}"><span class="tool">{escape(p.tool)}</span>'
            f'<span class="perm">{escape(p.permission)}</span></label>'
            f"<div>{escape(p.summary)}</div>{target}{conflict}</div></li>"
        )
    return f'<ul class="writes">{"".join(rows)}</ul>'


def _deadline(seconds: float | None) -> str:
    """How long is left, or that the question can no longer be answered.

    `None` is not "expired" specifically - it is also what a restart looks like,
    because pending confirmations live in memory and a restart discards every
    one of them. Both mean the same thing to the person reading: this cannot be
    approved any more and the run has to be started again. Saying so plainly
    beats a countdown that was wrong the moment the backend came back.
    """
    if seconds is None:
        return (
            '<span class="gone">can no longer be answered - it expired or Kai '
            "restarted. Start the run again.</span>"
        )
    if seconds < 90:
        return f'<span class="soon">{int(seconds)}s left to answer</span>'
    return f'<span class="left">{int(seconds // 60)} min left to answer</span>'


def _noticed(count: int) -> str:
    """How many things Kai has worked out and nobody has agreed to.

    **A count, and never the content.** `auth.py` lets the diary cookie render
    this page only while what it shows is *"status and pending actions, never
    memories"*, and a preference is a memory. How many are waiting is status;
    what they say is not. So the number is server-rendered and the sentences
    are fetched with the real token, the same split the approve buttons already
    make.

    This exists because the confirmation gate was built and nothing announced
    it. An inferred preference sat inert and invisible, which is a worse
    failure than the one the gate prevents: silently doing nothing looks
    identical to having nothing to do.
    """
    if not count:
        return (
            '<p class="empty">Kai has not worked anything out about how you '
            "want it to behave.</p>"
        )
    things = "thing" if count == 1 else "things"
    return (
        f'<div class="noticed"><p class="what">Kai has noticed {count} '
        f"{things} about how you want it to behave.</p>"
        '<p class="summary">Nothing here is shaping replies. It will not until '
        "you agree to it, one at a time. Review personal memory in its "
        "dedicated view.</p></div>"
    )


def _candidates(count: int) -> str:
    """How many preferences are ready to become part of who Kai is.

    A count, for the reason `_noticed` gives: the number is status, the
    sentence is a memory. Bound by the same rule and fetched the same way.

    This is the top of `specs/phase-4.md` §4's ladder, and it gets a section
    for the reason the rung below it did: the confirmation gate was built and
    nothing announced it, so inferred preferences sat inert and invisible for a
    week. A promotion nobody is told about would be the same failure one rung
    higher - and this one is quieter still, because a candidate that is never
    promoted looks exactly like having no candidates.
    """
    if not count:
        return (
            '<p class="empty">Nothing has been noticed often enough yet to be '
            "worth making part of who Kai is.</p>"
        )
    things = "preference" if count == 1 else "preferences"
    return (
        f'<div class="noticed"><p class="what">{count} {things} '
        "you have agreed to keep coming up.</p>"
        '<p class="summary">They already shape replies. Making one a trait '
        "changes who Kai is, which is more permanent - so it asks you for a "
        "word in the dedicated memory view.</p></div>"
    )


def _critique(findings: list[Any]) -> str:
    """What Kai has noticed about itself.

    Server-rendered in full. These findings describe Kai's own machinery rather
    than a personal memory, and are useful alongside live health status.

    Nothing here is actionable, and there is deliberately no button.
    `specs/phase-4.md` §14 ends "it generates findings, it changes nothing", and
    an Approve next to one of these would be the first step of the thing that
    sentence forbids.
    """
    if not findings:
        return (
            '<p class="empty">Nothing stands out in how Kai has been '
            "running lately.</p>"
        )
    items = "".join(
        f'<div class="item"><p>{escape(f.summary)}'
        f'<span class="when"> &middot; {escape(f.evidence)}'
        # The check's own words. "every registered node is offline" is where to
        # look; the count is only a reason to.
        + (f" &middot; {escape(f.detail)}" if f.detail else "")
        + "</span></p>"
        f'<span class="said">{escape(f.severity.value)}</span></div>'
        for f in findings
    )
    count = len(findings)
    return (
        f'<div class="noticed"><p class="what">Kai has noticed {count} thing'
        f"{'' if count == 1 else 's'} about how it has been running.</p>"
        '<p class="summary">Read from its own records, not from this moment - '
        "so a light that is green now can still appear here. Nothing acts on "
        "these.</p>"
        f"{items}</div>"
        # Not rendered with the findings, because asking costs a generation and
        # this page renders on every load. `specs/phase-4.md` §16 puts advice at
        # "recommend -> explain" and stops before "approve", so this button asks
        # for an opinion and there is still nothing anywhere that applies one.
        '<div class="noticed"><p class="summary">Kai can suggest what to '
        "consider about these. It takes a few seconds and changes nothing.</p>"
        '<button class="go" id="show-advice">Ask for advice</button>'
        '<span class="said" id="advice-said"></span>'
        '<div id="advice-list"></div></div>'
    )


def _waiting(runs: list[Any], remaining: dict[int, float | None] | None = None) -> str:
    if not runs:
        return (
            '<p class="empty">Nothing is waiting for you. Kai has not asked to '
            "change anything.</p>"
        )
    cards = []
    for run in runs:
        queued = [p for p in run.proposals if p.state == "queued"]
        clock = (
            f" &middot; {_deadline((remaining or {}).get(run.id))}"
            if remaining is not None
            else ""
        )
        cards.append(
            f'<form class="card waiting" data-run="{run.id}">'
            f'<p class="goal">{escape(run.goal)}</p>'
            f'<p class="meta">run #{run.id} &middot; {len(queued)} change'
            f"{'' if len(queued) == 1 else 's'} waiting{clock}</p>"
            f"{_writes(queued)}"
            f'<p class="rule">A batch is answered once and in full: anything '
            f"you do not approve is refused. There is no deciding later.</p>"
            f'<div class="actions">'
            f'<button type="submit" class="go" disabled>Approve selected</button>'
            f'<button type="button" class="no" data-reject="1">Refuse all</button>'
            f'<span class="said"></span></div></form>'
        )
    return "".join(cards)


def _in_flight(runs: list[Any], plans: list[Any], activity: str) -> str:
    rows = [f"<dt>device</dt><dd>{escape(activity)}</dd>"]
    for run in runs:
        rows.append(
            f"<dt>run #{run.id}</dt><dd>{escape(run.goal)} "
            f"&mdash; {len(run.steps)} step(s) done</dd>"
        )
    for plan in plans:
        nxt = plan.next_step
        if nxt is not None:
            done, total = plan.progress
            rows.append(
                f"<dt>plan #{plan.id}</dt><dd>{escape(plan.goal)} &mdash; "
                f"{done}/{total}, next: {escape(nxt.description)}</dd>"
            )
    if len(rows) == 1:
        rows.append('<dt></dt><dd class="empty">nothing in progress</dd>')
    return f'<dl class="rows">{"".join(rows)}</dl>'


def _usage(models: list[Any]) -> str:
    """What each model actually did, sized against the busiest one.

    A bar rather than a number because the useful question is proportion - which
    model is doing the work - and a column of integers makes that arithmetic the
    reader's job. `prompt_tokens` is shown beside `tokens` because it is usually
    much the larger of the two: a long conversation is re-sent every turn, and a
    usage figure that hides that reads as though Kai is cheap.
    """
    if not models:
        return '<p class="empty">Nothing has been asked of a model yet.</p>'
    busiest = max(m.calls for m in models) or 1
    rows = []
    for m in sorted(models, key=lambda m: -m.calls):
        width = max(2, round(100 * m.calls / busiest))
        timing = f"{m.avg_ms:.0f}ms avg" if m.avg_ms else "no timing"
        rows.append(
            f'<div class="use"><div class="use-name">{escape(m.model)}</div>'
            f'<div class="bar"><span style="width:{width}%"></span></div>'
            f'<div class="use-n">{m.calls} call{"" if m.calls == 1 else "s"}</div>'
            f'<div class="use-t">{timing} &middot; {m.tokens} out, '
            f"{m.prompt_tokens} in</div></div>"
        )
    return "".join(rows)


def _health(dash: Any) -> str:
    now = datetime.now(UTC)
    rows = []
    counts: dict[str, int] = {}
    failing_since = {f.name: f.since for f in dash.failures}
    for check in dash.checks:
        stale = now - check.at > timedelta(minutes=dash.checks_stale_after_minutes)
        label = f"stale (last {check.verdict})" if stale else check.verdict
        key = "stale" if stale else check.verdict
        counts[key] = counts.get(key, 0) + 1
        since = failing_since.get(check.name)
        duration = f"; failing since {_when(since)}" if since else ""
        rows.append(
            f"<dt>{escape(check.name)}</dt><dd>{escape(label)} — "
            f"{escape(check.observed)} "
            f'<span class="target">checked {_when(check.at)}{duration}</span></dd>'
        )
    if dash.checks_unreadable:
        checks = '<span class="pill bad">checks unavailable</span>'
    elif not counts:
        checks = '<span class="pill">not yet checked</span>'
    elif set(counts) == {"pass"}:
        checks = f'<span class="pill ok">{counts["pass"]} passing</span>'
    else:
        checks = " ".join(
            f'<span class="pill{" bad" if key == "fail" else ""}">'
            f"{count} {escape(key)}</span>"
            for key, count in counts.items()
        )
    failures = "".join(rows)
    nodes = (
        ", ".join(
            f"{escape(n.name)} {escape(n.status)}"
            + (f" {n.latency_ms:.0f}ms" if n.latency_ms else "")
            for n in dash.nodes
        )
        or "none"
    )
    return (
        f'<dl class="rows">'
        f"<dt>checks</dt><dd>{checks} "
        f'<span class="target">last run {_when(dash.checks_last_run)}</span></dd>'
        f"{failures}"
        f"<dt>nodes</dt><dd>{nodes}</dd>"
        f"<dt>calls</dt><dd>{dash.calls_last_minute} in the last minute, "
        f"{dash.refusals_last_hour} refused in the last hour</dd>"
        f"<dt>tools</dt><dd>{'enabled' if dash.tools_enabled else 'disabled'}</dd>"
        f"<dt>environment</dt><dd>{escape(dash.environment)}</dd>"
        f"</dl>"
    )


def _overview(dash: Any) -> tuple[str, str, str]:
    """Summarise recorded checks without upgrading missing or old data."""
    if dash.stopped:
        return "Stopped", "bad", "Kai is stopped. Review the stop reason below."
    if dash.checks_unreadable:
        return (
            "Checks unavailable",
            "bad",
            "The check recorder could not be read; inspect the recorder "
            "before trusting health.",
        )
    if not dash.checks:
        return "Health unknown", "warn", "No recorded checks are available yet."
    now = datetime.now(UTC)
    stale = [
        c
        for c in dash.checks
        if now - c.at > timedelta(minutes=dash.checks_stale_after_minutes)
    ]
    failing = [c for c in dash.checks if c.verdict == "fail" and c not in stale]
    if failing:
        names = ", ".join(c.name for c in failing)
        return (
            "Needs attention",
            "bad",
            f"Failing checks: {names}. Open Health for evidence and recovery details.",
        )
    if stale:
        return (
            "Checks stale",
            "warn",
            "Some recorded checks are old. Run or inspect the health checks "
            "before acting on them.",
        )
    if any(c.verdict not in {"pass", "skipped"} for c in dash.checks):
        return (
            "Health uncertain",
            "warn",
            "Some checks are unknown or unavailable. Read their recorded "
            "reasons below.",
        )
    if all(c.verdict == "skipped" for c in dash.checks):
        return "Checks skipped", "warn", "No check has passed in this snapshot."
    if any(c.verdict == "skipped" for c in dash.checks):
        return (
            "Checks incomplete",
            "warn",
            "Some checks were skipped. Read their recorded reasons below.",
        )
    return "Kai is responding", "ok", "Recorded checks have no current failures."


def render(
    *,
    dashboard: Any,
    awaiting: list[Any],
    remaining: dict[int, float | None] | None = None,
    running: list[Any],
    plans: list[Any],
    activity: str = "idle",
    noticed: int = 0,
    candidates: int = 0,
    findings: list[Any] | None = None,
    version: str = "",
    rendered_at: datetime | None = None,
) -> str:
    """The whole page.

    Everything is passed in already read. This module composes nothing and
    fetches nothing, so a store that is unavailable is the caller's problem to
    degrade - which is what `routes/console.py` does, and why the page still
    renders when half of Kai is unreachable.
    """
    stopped = (
        f'<div class="stopped">Kai is stopped. '
        f"{escape(dashboard.stop_reason or 'No reason given.')} "
        f"Nothing will run until it is released.</div>"
        if dashboard.stopped
        else ""
    )
    headline, tone, explanation = _overview(dashboard)
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>Kai</title>"
        f"<style>{STYLE}</style></head><body><main>"
        '<header class="mast"><div class="mast-identity">'
        '<span class="kai-emblem" aria-hidden="true">✦</span><div>'
        '<span class="kai-kicker">Kai · operations book</span><h1>Kai operations</h1>'
        '<p class="sub">Both machines, current work, and decisions waiting for you. '
        f'<span class="asof">Updated as of {_when(rendered_at)}</span></p></div></div>'
        '<div class="mast-actions">'
        f'<span class="summary {tone}" role="status">{escape(headline)}</span>'
        '<div class="mast-shortcuts" role="group" aria-label="System status actions">'
        '<a class="mast-button primary" href="/">Return to Kai</a>'
        '<a class="mast-button" id="refresh-status" href="/console" '
        'aria-label="Refresh system status">Refresh</a></div>'
        f'<a class="decision-count" href="#approvals">{len(awaiting)} '
        f"{'decision' if len(awaiting) == 1 else 'decisions'} "
        "waiting →</a></div></header>"
        '<nav class="jump" aria-label="Console areas">'
        '<a href="#overview">Overview</a><a href="#systems">Systems</a>'
        '<a href="#activity">Activity</a><a href="#approvals">Approvals</a></nav>'
        f"{stopped}"
        '<section class="section" id="overview"><h2><span '
        'class="chapter-number" aria-hidden="true">01</span>Overview</h2>'
        f'<div class="alerts" id="alerts" aria-live="polite"><div class="alert {tone}">'
        f"<strong>{escape(headline)}</strong><p>{escape(explanation)}</p></div></div>"
        f"{_health(dashboard)}</section>"
        '<section class="section" id="systems"><h2><span '
        'class="chapter-number" aria-hidden="true">02</span>Systems</h2>'
        '<p class="section-note">Fresh telemetry is labelled by observation time. '
        "A reachable model server does not prove the workload gate is idle.</p>"
        '<div class="grid" id="system-cards" aria-live="polite">'
        '<div class="card system-card">Venus · checking telemetry…</div>'
        '<div class="card system-card">Gaming PC · checking telemetry…</div></div>'
        '<div class="compute" id="compute" aria-live="off">'
        '<span class="grp"><span class="k">compute</span> checking...</span>'
        "</div></section>"
        '<section class="section" id="activity"><h2><span '
        'class="chapter-number" aria-hidden="true">03</span>Activity</h2>'
        '<div class="activity-list" id="compute-activity" aria-live="polite">'
        '<div class="activity-row">Waiting for telemetry…</div></div>'
        "<h2>Runs and plans</h2>"
        f"{_in_flight(running, plans, activity)}"
        "<h2>Model usage</h2>"
        f"{_usage(dashboard.models)}</section>"
        '<section class="section" id="approvals"><h2><span '
        'class="chapter-number" aria-hidden="true">04</span>Approvals</h2>'
        "<h2>Waiting for you</h2>"
        f"{_waiting(awaiting, remaining)}"
        "<h2>What Kai has noticed</h2>"
        f"{_noticed(noticed)}"
        "<h2>Ready to become part of who Kai is</h2>"
        f"{_candidates(candidates)}"
        '<details class="token" id="approval-credentials">'
        "<summary>Approval credentials "
        "(only needed to approve or reject actions)</summary>"
        '<label for="token">API bearer token. Held in this browser tab only; '
        "never stored on the server."
        '<input id="token" type="password" autocomplete="off" '
        'placeholder="Bearer token"></label></details>'
        "</section>"
        "<h2>What Kai has noticed about itself</h2>"
        f"{_critique(findings or [])}"
        f"<footer>Kai {escape(version)} &middot; browsing uses your signed-in "
        "session. The API token is reserved for approving or rejecting actions. "
        "Read-only observations and advice are available without it."
        "</footer>"
        f"</main><script>{SCRIPT}</script></body></html>"
    )
