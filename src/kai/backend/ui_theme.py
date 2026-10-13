"""Small shared visual language for Kai's room and operations menu.

Both pages remain server-rendered, with no asset pipeline or frontend framework.
"""

from typing import Final

THEME_STYLE: Final[str] = """
:root {
  --kai-paper: #f3eddf;
  --kai-surface: #fffaf0;
  --kai-raised: #fffdf7;
  --kai-ink: #283b37;
  --kai-muted: #536661;
  --kai-border: #c7b99f;
  --kai-forest: #295d54;
  --kai-forest-hover: #1e4b43;
  --kai-gold: #80561c;
  --kai-coral: #a94f46;
  --kai-good: #286b50;
  --kai-bad: #a33437;
  --kai-shadow: 0 14px 34px rgba(67, 52, 31, .12);
  --kai-display: "Iowan Old Style", "Palatino Linotype", Georgia, serif;
  --kai-ui: "Trebuchet MS", "Segoe UI", system-ui, sans-serif;
}
@media (prefers-color-scheme: dark) {
  :root {
    --kai-paper: #1c2927;
    --kai-surface: #243630;
    --kai-raised: #2c4037;
    --kai-ink: #f4ecda;
    --kai-muted: #c5d0c1;
    --kai-border: #677966;
    --kai-forest: #addbc1;
    --kai-forest-hover: #d2f0dc;
    --kai-gold: #f0c17d;
    --kai-coral: #f4a799;
    --kai-good: #91dfb2;
    --kai-bad: #ffaaa9;
    --kai-shadow: 0 16px 36px rgba(0, 0, 0, .24);
  }
}
.kai-kicker {
  color: var(--kai-forest); font: 700 .72rem/1.2 var(--kai-ui);
  letter-spacing: .18em; text-transform: uppercase;
}
.kai-emblem {
  display: inline-grid; place-items: center; flex: none;
  width: 2.5rem; height: 2.5rem; border-radius: 50%;
  border: 1px solid var(--kai-gold); color: var(--kai-forest);
  background: radial-gradient(circle at 35% 25%, var(--kai-raised), var(--kai-paper));
  box-shadow: inset 0 0 0 3px var(--kai-surface);
  font: 1.35rem/1 var(--kai-display);
}
.kai-button {
  min-width: 48px; min-height: 48px; touch-action: manipulation;
  border: 1px solid var(--kai-border); border-radius: 13px;
  color: var(--kai-ink); background: var(--kai-raised);
  box-shadow: 0 3px 0 rgba(83, 64, 37, .14);
  transition: transform .14s ease, box-shadow .14s ease, background .14s ease;
}
.kai-button:hover { background: var(--kai-surface); border-color: var(--kai-gold); }
.kai-button:active, .kai-button.tapped {
  transform: translateY(2px); box-shadow: 0 1px 0 rgba(83, 64, 37, .14);
}
.kai-button:focus-visible, button:focus-visible, a:focus-visible, select:focus-visible,
input:focus-visible, textarea:focus-visible, summary:focus-visible {
  outline: 3px solid var(--kai-gold); outline-offset: 3px;
}
@media (prefers-reduced-motion: reduce) {
  .kai-button { transition: none; }
}
"""
