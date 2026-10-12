"""The diary as a web page.

Rendered with `html.escape` and f-strings rather than a template engine. The
spec named Jinja2; this is a deliberate departure and the reason is packaging,
not taste. A template engine means template *files*, which means declaring
package data in `pyproject.toml` and a second way for an install to be
subtly broken - a real cost for one page whose entire dynamic content is a
list of entries. It follows the precedent `parse_env_file` set for `.env`:
stdlib where stdlib is genuinely enough.

Everything interpolated goes through `_esc`. The body of an entry is text a
language model wrote, which is exactly the kind of input that must never reach
a page unescaped.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from html import escape

from kai.diary.models import Entry

STYLE = """
:root {
  color-scheme: light dark;
  --bg: #fbfaf7;
  --ink: #1e1c1a;
  --muted: #6d675f;
  --rule: #e2ddd4;
  --accent: #7a5c3e;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #14130f;
    --ink: #e9e5dd;
    --muted: #948d82;
    --rule: #2c2a25;
    --accent: #c8a37a;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 3rem 1.25rem 6rem;
  background: var(--bg);
  color: var(--ink);
  font: 1.0625rem/1.7 Iowan Old Style, Palatino, Georgia, serif;
  overflow-wrap: break-word;
}
.page { max-width: 34rem; margin: 0 auto; }
.screen {
  min-height: 100vh;
  min-height: 100svh;
  padding: 0;
  overflow: hidden;
  display: grid;
  place-items: center;
}
.page.screen-page {
  width: 100%;
  max-width: none;
  min-height: 100vh;
  min-height: 100svh;
  margin: 0;
  padding: clamp(2rem, 7vw, 7rem);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
}
.screen-page .home { display: none; }
.screen-page h1 { font-size: clamp(1.25rem, 3vw, 3rem); }
.screen-page .count { margin-bottom: 2rem; font-size: clamp(1rem, 1.5vw, 1.25rem); }
.screen-page form.login { width: min(34rem, 100%); margin: 0; text-align: left; }
.screen-page button { width: 100%; }
h1 {
  font-size: 1rem;
  font-weight: 600;
  letter-spacing: 0.18em;
  text-transform: uppercase;
  color: var(--muted);
  margin: 0 0 0.35rem;
}
.count { color: var(--muted); font-size: 0.9rem; margin: 0 0 3.5rem; }
article { margin: 0 0 4rem; }
article + article { border-top: 1px solid var(--rule); padding-top: 2.5rem; }
time {
  display: block;
  font-size: 0.8125rem;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--muted);
  margin-bottom: 0.4rem;
}
h2 {
  font-size: 1.5rem;
  line-height: 1.25;
  font-weight: 600;
  margin: 0 0 1.25rem;
  text-wrap: balance;
}
p { margin: 0 0 1.1rem; }
.meta {
  margin-top: 1.5rem;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.75rem;
  color: var(--muted);
}
.mood { color: var(--accent); }
.empty { color: var(--muted); }
nav { margin-top: 2rem; font-size: 0.9rem; }
a { color: var(--accent); }
a:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
form.login { margin-top: 2rem; }
label { display: block; font-size: 0.9rem; color: var(--muted); margin-bottom: 0.5rem; }
input[type="password"] {
  width: 100%;
  padding: 0.7rem 0.75rem;
  font: inherit;
  font-size: 1rem;
  color: var(--ink);
  background: transparent;
  border: 1px solid var(--rule);
  border-radius: 4px;
}
input:focus-visible, button:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
button {
  min-height: 48px; min-width: 48px; touch-action: manipulation;
  margin-top: 1rem;
  padding: 0.7rem 1.4rem;
  font: inherit;
  font-size: 0.95rem;
  color: var(--bg);
  background: var(--accent);
  border: 0;
  border-radius: 4px;
  cursor: pointer;
}
.error { color: #b3261e; font-size: 0.9rem; margin-top: 1rem; }
@media (prefers-color-scheme: dark) { .error { color: #f2b8b5; } }
.signout { margin-top: 3rem; }
.signout button {
  margin: 0;
  padding: 0;
  font-size: 0.9rem;
  color: var(--muted);
  background: none;
  text-decoration: underline;
}
"""


def _esc(value: object) -> str:
    return escape(str(value), quote=True)


def _paragraphs(body: str) -> str:
    """Blank-line-separated text into paragraphs, escaped."""
    blocks = [block.strip() for block in body.split("\n\n") if block.strip()]
    return "\n".join(f"<p>{_esc(block)}</p>" for block in blocks) or "<p></p>"


def _long_date(day: date) -> str:
    """`Sunday 3 August 2026`. Built by hand because `%-d` is a glibc
    extension, and a date format is not worth a portability footnote."""
    return f"{day:%A} {day.day} {day:%B %Y}"


def _article(entry: Entry) -> str:
    heading = (
        f"<h2>{_esc(entry.title)}</h2>"
        if entry.title
        else '<h2 class="empty">Untitled</h2>'
    )
    mood = f'<span class="mood">{_esc(entry.mood)}</span> · ' if entry.mood else ""
    return f"""<article>
<time datetime="{_esc(entry.entry_date.isoformat())}">\
{_esc(_long_date(entry.entry_date))}</time>
{heading}
{_paragraphs(entry.body)}
<p class="meta">{mood}{_esc(entry.model)} · {_esc(entry.personality_hash)}</p>
</article>"""


def _document(title: str, body: str, *, fullscreen: bool = False) -> str:
    body_class = ' class="screen"' if fullscreen else ""
    page_class = "page screen-page" if fullscreen else "page"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(title)}</title>
<style>{STYLE}</style>
</head>
<body{body_class}>
<div class="{page_class}">
<p class="home"><a href="/">&larr; Kai</a></p>
{body}
</div>
</body>
</html>
"""


def login(name: str = "Kai", *, failed: bool = False) -> str:
    """The front door.

    Lives beside the diary because it exists only to reach it and shares its
    stylesheet - but it knows nothing about tokens, cookies or comparison. It
    renders a form; `kai.backend.auth` decides what the form is worth.

    The field is `type="password"` so the token is not shown on a phone in
    public, and the form is POSTed so it never reaches a URL, a log or a
    Referer.
    """
    error = (
        '<p class="error" role="alert">That token was not right.</p>' if failed else ""
    )
    return _document(
        f"Sign in to {name}",
        f"""<h1>{_esc(name)}</h1>
<p class="count">Sign in to chat, diary, and system status.</p>
<form class="login" method="post" action="/login">
<label for="token">Access token</label>
<input type="password" id="token" name="token" autocomplete="current-password"
       autofocus required>
<button type="submit">Open Kai</button>
{error}
 </form>""",
        fullscreen=True,
    )


def render(
    entries: Sequence[Entry],
    *,
    name: str = "Kai",
    total: int = 0,
    older: date | None = None,
    signed_in: bool = False,
) -> str:
    """The whole page, as one self-contained document.

    `older` is the date to page back from, or None when this is the end of the
    archive. Days with no entry are simply absent: the diary does not write on
    a day nothing happened, and drawing a placeholder for one would put a
    silence on the page as though it were a gap in the record.
    """
    if entries:
        body = "\n".join(_article(entry) for entry in entries)
        count = f"{total} {'entry' if total == 1 else 'entries'}"
    else:
        body = (
            '<p class="empty">Nothing written yet. An entry appears after the '
            "first day with something in it.</p>"
        )
        count = "no entries yet"

    nav = (
        f'<nav><a href="/diary?before={_esc(older.isoformat())}">Older →</a></nav>'
        if older is not None
        else ""
    )
    # Only when a cookie is what got them in. A phone that cannot sign out is a
    # phone that stays signed in, and the whole page is the private part.
    signout = (
        '<form class="signout" method="post" action="/logout">'
        '<button type="submit">Sign out</button></form>'
        if signed_in
        else ""
    )

    return _document(
        f"{name}'s diary",
        f"""<h1>{_esc(name)}'s diary</h1>
<p class="count">{_esc(count)}</p>
<main>
{body}
</main>
{nav}
{signout}""",
    )
