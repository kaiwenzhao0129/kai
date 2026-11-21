"""Final room chrome for Kai's touchscreen UI."""

from typing import Final

PRODUCT_STYLE: Final[str] = """
/* Kai's room: quiet chrome around a warm, full-bleed scene. */
:root {
  color-scheme: dark;
  --kai-paper:#101a1c;
  --kai-surface:#1a282a;
  --kai-raised:#243538;
  --kai-ink:#f4f0e7;
  --kai-muted:#b7c6c0;
  --kai-border:#405653;
  --kai-forest:#b6d5bf;
  --kai-forest-hover:#d0e5d3;
  --kai-gold:#e2b677;
  --kai-coral:#e09a87;
  --kai-good:#9ed6ad;
  --kai-bad:#f7aaa0;
  --kai-shadow:0 20px 48px rgba(0,0,0,.22);
  --kai-ui:"Segoe UI Variable", "Segoe UI", system-ui, sans-serif;
}
html, body { background:var(--kai-paper); }
body::before, body::after { display:none; }
.shell { max-width:none; padding:10px; gap:10px; background:
  radial-gradient(circle at 50% -20%,rgba(118,153,128,.12),transparent 55%),
  var(--kai-paper); }
.glass { border-color:var(--kai-border); background:var(--kai-surface);
  box-shadow:var(--kai-shadow); }
.stage { gap:10px; padding:11px; border-radius:22px; background:var(--kai-surface); }
.room-head { min-height:55px; padding:0 6px; gap:10px; }
.room-identity { gap:10px; }
.room-identity .kai-emblem { width:39px; height:39px; font-size:1rem;
  border-color:rgba(226,182,119,.65); color:var(--kai-gold);
  background:#253735; box-shadow:none; }
.room-identity .kai-kicker { color:var(--kai-gold); font-size:.63rem;
  letter-spacing:.16em; }
.room-identity strong { color:var(--kai-ink); font:600 1.17rem/1.15 var(--kai-ui);
  letter-spacing:-.025em; }
.room-actions { gap:6px; }
.room-actions .kai-button { min-height:43px; padding:.4rem .72rem;
  color:var(--kai-ink); background:transparent; border-color:var(--kai-border);
  border-radius:11px; box-shadow:none; font-weight:600; font-size:.83rem; }
.room-actions .kai-button:hover { background:var(--kai-raised); }
.view-switch { position:absolute; top:18px; left:50%; transform:translateX(-50%);
  z-index:6; margin:0; align-self:auto; padding:3px;
  border-color:var(--kai-border); background:#263739;
  box-shadow:0 5px 15px rgba(0,0,0,.15); }
.view-switch button, .view-switch a { min-height:39px; min-width:75px;
  padding:.3rem .75rem; color:var(--kai-muted); font-size:.79rem; }
.view-switch button[aria-pressed="true"] { background:var(--kai-forest);
  color:#142522; box-shadow:0 2px 7px rgba(0,0,0,.18); }
.view-switch button:hover:not([aria-pressed="true"]),
.view-switch a:hover { background:#35494a; color:var(--kai-ink); }
.shell:not(.chat-open) #stage, .shell.chat-open #stage, #stage {
  min-height:0; border:1px solid #40504c; border-radius:17px;
  box-shadow:0 12px 30px rgba(0,0,0,.19); }
#stage::before { background:linear-gradient(180deg,rgba(9,18,19,.22),
  transparent 24%,transparent 75%,rgba(9,18,19,.28)); }
.room-info { top:12px; left:12px; max-width:240px; }
#room-clock { width:max-content; padding:8px 11px;
  border:1px solid rgba(255,255,255,.13);
  border-radius:11px; background:rgba(17,30,31,.82); color:#fffaf0;
  box-shadow:0 7px 20px rgba(0,0,0,.16); backdrop-filter:blur(12px); }
#room-time { font:600 1.13rem/1.1 var(--kai-ui); }
#room-date { color:#d5ddd4; font-size:.71rem; }
#room-connection { display:block; max-width:205px; padding:4px 8px;
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
  border:1px solid rgba(255,255,255,.11); border-radius:8px;
  background:rgba(17,30,31,.78); color:#d9e9df; font-size:.67rem; }
#room-connection[data-state="unknown"] { color:#d9e9df; }
.scene-shortcut { top:12px; right:12px; width:185px; gap:3px;
  padding:8px 9px; border:1px solid rgba(255,255,255,.14);
  border-radius:11px; background:rgba(17,30,31,.82);
  box-shadow:0 7px 20px rgba(0,0,0,.17); backdrop-filter:blur(12px); }
.scene-shortcut label { color:#d0d9d0; font-size:.59rem; }
.scene-shortcut select { min-height:36px; border:1px solid #566a62;
  border-radius:7px; color:#f4f0e7; background:#263735;
  font-size:.8rem; padding:0 5px; }
#scene-switch-status { color:#c4dfc9; font-size:.61rem; }
.scene-caption { left:12px; bottom:12px; max-width:290px;
  padding:10px 12px; border:1px solid rgba(255,255,255,.14);
  border-radius:12px; background:rgba(17,30,31,.84); opacity:1;
  color:#f4f0e7; box-shadow:0 8px 22px rgba(0,0,0,.18);
  backdrop-filter:blur(12px); }
.scene-caption .name { color:#fffaf0; font:600 1.02rem/1.1 var(--kai-ui);
  letter-spacing:-.02em; }
.scene-caption .mood { color:#e2b677; font-size:.59rem; letter-spacing:.16em; }
.scene-caption .room-state { margin:.3rem 0 0; gap:.25rem .6rem; }
.scene-caption #activity-status, .scene-caption #camera-indicator,
.scene-caption #voice-state { color:#d5e3d8; font-size:.72rem; text-align:left; }
.scene-caption #touch-feedback { color:#e2b677; font-size:.69rem; }
#avatar-loading { color:#fffaf0; background:rgba(17,30,31,.88);
  border:1px solid rgba(255,255,255,.16); box-shadow:0 8px 24px rgba(0,0,0,.2); }
.stage-controls, .shell:not(.chat-open) .stage-controls {
  grid-template-columns:repeat(7,minmax(0,1fr)); gap:3px; margin:0;
  padding:5px; min-height:68px; border:1px solid var(--kai-border);
  border-radius:15px; background:#213133; box-shadow:none; }
.stage-controls button { min-height:56px; padding:5px 4px; border:1px solid transparent;
  border-radius:10px; color:#dce8df; background:transparent;
  box-shadow:none; font-size:.84rem; font-weight:600; }
.stage-controls .control-icon { height:1.12rem; font-size:1.1rem;
  color:#b6d5bf; }
.stage-controls button:hover { color:#fff; background:#34494a;
  border-color:#4d6561; box-shadow:none; transform:none; }
.stage-controls #chat-toggle { color:#142522; background:var(--kai-forest); }
.stage-controls #chat-toggle .control-icon { color:#142522; }
.stage-controls #quick-mic { background:#354b47; color:#fffaf0; }
.stage-controls [data-touch="pat"], .stage-controls #activity-toggle {
  border-left-color:#52635b; border-radius:3px 10px 10px 3px; }
.stage-controls button[aria-pressed="true"] { background:var(--kai-gold);
  color:#1b2625; border-color:transparent; }
.stage-controls button[aria-pressed="true"] .control-icon { color:#1b2625; }
.stage-controls button:disabled { opacity:.45; background:transparent; }
.talk { background:var(--kai-surface); }
.talk-head { border-color:var(--kai-border); }
.talk-head h2 { color:var(--kai-ink); }
.compose { background:#223235; }
#say { background:#132224; color:var(--kai-ink); }
.msg.you { background:#355149; }
.msg.kai { background:#263a3b; }
.settings-panel { background:var(--kai-surface); }
.settings-nav { background:var(--kai-surface); }
.settings-nav button[aria-selected="true"] { background:var(--kai-forest);
  color:#142522; }
.shell.chat-open .view-switch, .shell.menu-open .view-switch {
  position:static; transform:none; align-self:center; }
@media (max-width:1020px) {
  .view-switch { position:static; transform:none; align-self:center; }
  .room-head { min-height:48px; }
}
@media (max-width:860px), (orientation:portrait) {
  .shell { padding:8px; }
  .stage { padding:9px; gap:8px; }
  .shell:not(.chat-open) #stage { height:auto; }
  .stage-controls, .shell:not(.chat-open) .stage-controls {
    grid-template-columns:repeat(7,minmax(0,1fr)); gap:3px; }
  .stage-controls button { min-height:59px; font-size:.79rem; }
  .scene-caption { max-width:270px; }
}
@media (max-width:690px) {
  .room-head { flex-wrap:wrap; }
  .room-actions { margin-left:auto; }
  .room-actions .kai-button { min-width:43px; }
  .view-switch { width:100%; }
  .view-switch button, .view-switch a { flex:1 1 0; min-width:0; }
  .stage-controls, .shell:not(.chat-open) .stage-controls {
    display:grid; overflow:visible; grid-template-columns:repeat(12,minmax(0,1fr)); }
  .stage-controls button { grid-column:span 3; }
  .stage-controls [data-touch="hug"], .stage-controls #activity-toggle,
  .stage-controls #quiet-toggle { grid-column:span 4; }
  .stage-controls:has(#activity-end:not([hidden])) button { grid-column:span 3; }
  .scene-shortcut { width:155px; }
  .scene-caption { max-width:60%; }
}

"""
