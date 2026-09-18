"""The page that is only the face.

Kept deliberately bare: the face, and a readout of the frame that drew it. It is
the debugging surface for the bus and the thing to open when the question is
"what does Kai think it is doing right now".

The face itself lives in `_face.py` and is shared with `home_page.py`, because
two copies would drift and a companion whose renderings disagree is the box of
parts `device.py` exists to prevent.

For what the face draws and why, read `_face.py`. This module is a frame around
it.
"""

from __future__ import annotations

from typing import Final

from kai.backend._face import FACE_CSS, FACE_JS, FACE_SVG

_STYLE: Final[str] = """
:root {
  color-scheme: light dark;
  --bg: #fbfaf7; --ink: #1e1c1a; --muted: #6d675f; --faint: #948d83;
  --rule: #e2ddd4; --skin: #f3ece0; --skin-edge: #ddd2c0;
  --eye: #1e1c1a; --sclera: #ffffff; --glow: #2c6ea8;
  --ok: #2f7d63; --warn: #b5761f; --dead: #a8402f;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #14130f; --ink: #ece7dd; --muted: #9a938a; --faint: #7b746b;
    --rule: #2b2924; --skin: #2a2721; --skin-edge: #3c3830;
    --eye: #f4efe6; --sclera: #16150f; --glow: #6fa8d8;
    --ok: #66b394; --warn: #d8a052; --dead: #d8776a;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0; min-height: 100vh; background: var(--bg); color: var(--ink);
  font: 14px/1.5 "IBM Plex Sans", system-ui, sans-serif;
  display: flex; flex-direction: column; align-items: center;
  justify-content: center; gap: 1.5rem; padding: 2rem 1rem;
}
#stage { width: min(78vw, 340px); }
svg { width: 100%; height: auto; display: block; }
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
  * { animation: none !important; }
}
"""

_BODY: Final[str] = """
<dl id="readout">
  <dt>state</dt>
  <dd><span id="state-dot">&#9679;</span> <span id="live">connecting</span></dd>
  <dt>activity</dt><dd id="r-activity">-</dd>
  <dt>emotion</dt><dd id="r-emotion">-</dd>
  <dt>expression</dt><dd id="r-expression">-</dd>
  <dt>gaze</dt><dd id="r-gaze">-</dd>
  <dt>revision</dt><dd id="r-revision">-</dd>
</dl>
<a id="link" href="/">the whole of Kai &rarr;</a>
"""

_READOUT_JS: Final[str] = """
// The readout is this page's business, not the face's, so it arrives through
// the hook rather than living inside the shared renderer.
window.onKaiState = (state) => {
  const put = (id, value) => { document.getElementById(id).textContent = value; };
  put("r-activity", state.activity ?? "-");
  put("r-emotion", state.emotion ?? "-");
  put("r-expression", state.expression ?? "-");
  const gy = (state.gaze?.yaw ?? 0).toFixed(2);
  const gp = (state.gaze?.pitch ?? 0).toFixed(2);
  put("r-gaze", `${gy}, ${gp}`);
  put("r-revision", state.revision ?? "-");
};
"""

PAGE: Final[str] = (
    '<!doctype html>\n<html lang="en">\n<head>\n'
    '<meta charset="utf-8">\n'
    '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
    "<title>Kai</title>\n<style>" + _STYLE + FACE_CSS + "</style>\n</head>\n"
    '<body data-activity="idle" data-emotion="neutral" data-live="no"'
    ' data-blink="no">\n<div id="stage">'
    + FACE_SVG
    + "</div>\n"
    + _BODY
    + "<script>\n"
    + _READOUT_JS
    + FACE_JS
    + "\n</script>\n</body>\n</html>\n"
)


def render() -> str:
    """The page. Constant, because the first SSE frame carries the state."""
    return PAGE
